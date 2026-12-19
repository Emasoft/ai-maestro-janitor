---
trdd-id: RYFF7ZZR
title: Consume secrets-shield-core as a runtime Node dependency instead of a vendored copy
column: todo
status: tasked
created: 2026-12-10T11:34:59+0100
updated: 2026-12-19T10:38:54+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: refactor
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-10T11:34:59+0100
---

# Consume secrets-shield-core as a runtime Node dependency instead of a vendored copy

## Approval log

- 2026-12-10T11:34:59+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-18T13:05:32+0100 — before publish run 11: close or re-column every dev card (project CLAUDE.md). Stash@{0}: restore only the IRAZ965A edit, the env-key usage note and the three live-secret cards by name; never drop the entry. Check that S6GX1DHN or its own card holds: issues-watch limit above 50, privacy-scan false-positive issue, temp-sweep MX696QSX, LAANID8O rewrite.
- 2026-12-18T13:35:50+0100 — the hold on 0e997b8d1 and 59f27524a is met: five shield test runs passed (2, 32, 12, 30, mod runner 1375/0; runs used absolute paths, no cd). The worker's marker review of the four files found one defect, README.md:304 prose, fixed in a35659986. Displayed markers in patterns.test.ts are display redaction (no full literal on disk). Still before run 11: close or re-column the dev cards.
- 2026-12-18T16:35:35+0100 — library session report, not verified here: optional passes for op jsonl is commit 42e6839 on its unpushed branch v050, in no release; with passes, the cards and email passes read string values only, so a card number written as a JSON number stays visible.
- 2026-12-18 — release cautions: (1) keep the three live-secret cards in stash@{0} until it is checked that restoring them cannot auto-commit or publish a secret (design/proposals/ is tracked and pushed); (2) the issue 430 comment must include the stricter published-parent rule correction (card QKPDLJCD) and the issue stays open until PA4MNRQR; (3) open question to the owner: publish despite the 70% CPU limit; the limit holds unless the owner answers yes.

## Owner order

- 2026-12-10, verbatim: "have you completed the secrets-shield-core configuration as a dependency installed at runtime like any other node library (as the anthropic docs suggest)?"

## Facts 2026-12-10

- Docs: the automatic plugin dependency install takes registry packages only; other dependencies need a SessionStart hook installing into CLAUDE_PLUGIN_DATA. This replaces the pinned-copy item of the TRDD-MX696QSX build plan.
- By the secrets-shield-core session, not checked here: no npm publish; Bun imports the release tgz, Node cannot (TypeScript); the tgz has no tests, so tests/test_secret_shield_known_misses.py would fail; the git tag has them; v0.2.1 lacks no committed janitor detection (code lines compared, tests not compared). Local-only files: register.ts, tests/shield.test.ts, tests/json-text.test.ts, timing changes.
- Held uncommitted diff for issues 402 and 410 in hooks/secret-shield/patterns.ts must reach the library first or be lost; 410 awaits the owner.
- Held fixes saved to local branch wip/held-fixes-20261210 (working tree unchanged). Issue 402 filed as Emasoft/secrets-shield-core#12. Issue 410 not approved; the shield stays as is.
- secrets-shield-core main e595d8c (new secret names) is waiting for a janitor test run before tagging; not run yet, peer told. Tests were never compared between the janitor and v0.2.1, so janitor test coverage may be lost on switch.
- Correction of 'the shield stays as is': the unapproved issue 410 loosening is still uncommitted in this checkout's hooks/secret-shield/patterns.ts, so scans run from this checkout use it (unquoted 123_456_789, 60*1000 and glyph runs are not hidden). Removal awaits the owner. A copy is on wip/held-fixes-20261210, rebuilt without the IRAZ965A card edit; trufflehog found nothing in it.
- Peer report, untested here: secrets-shield-core main leaves visible a line that starts with a secret assignment followed by more words (e.g. password, then 'npm start'); an unpushed mid-line pass hides it, with four cases still visible: label 'PASS:'; name 'credentials' with value include/omit/same-origin; unquoted capitalised type name ending '?'; backticked file name, version or template with '${'. Peer also plans export redactAnsi in core/ansi.ts and bridge op 'ansi'; no name clash found. The janitor's own shield was not checked for that gap.
- Filed https://github.com/Emasoft/secrets-shield-core/issues/13 at the owner's request for the line-start gap above. It overlaps that repo's issue 7 (step 2); linked there, left open.
- Janitor copy: KNOWN-MISSES entry assignment-after-text-on-the-same-line (TRDD-0UVFDPQP) says its line pass is anchored to the whole line; so by reading, not run, a line-start assignment followed by more words is probably visible here too, and mid-line ones are a documented miss.
- Library issue 7 asks consumers to say if step 2 breaks them (a hidden value is also hidden where repeated). Replied: not run yet.

## Open before build

- Decide: behaviour when the library is absent (never pass silently); one library path resolver for callers without CLAUDE_PLUGIN_DATA; pin the tarball sha256 read via gh; where the manifest lives so the automatic install does not apply; where the known-misses test gets the library tests.

## Library issue 15 exemption 2026-12-11

Check before adopting any release that has it (owner has not approved; shield is never weakened on real secrets): only a backtick string of ${...} parts with only - _ . : / outside them, also before the first and after the last part; dot access only, no [...]; call arguments are nothing, plain names, member accesses or integers of 1-2 digits. Tests must show these stay reported: literal prefix, literal suffix, bracket index with a long number, call with a 3+ digit number or a string. The prefix, suffix and bracket limits are requested from the peer, not yet confirmed.
Also required: each ${...} part is only a plain name, member access or call, with no quotes and no :- or || fallback. Must stay reported: ${PASS:-realsecret} and ${x || "realsecret"}. Owner was asked for a yes or no on the whole exemption; until a yes, do not adopt a release that has it.
Peer secrets-shield-core-eb accepted the prefix, suffix, bracket-index, long-number, ${PASS:-...} and ${x || "..."} tests, to be added only if the owner says yes. This supersedes "not yet confirmed" above. Nothing implemented.

## Dependency order 2026-12-17

- Owner order 2026-12-17: the janitor and secrets-shield-core must not both maintain the shield; the janitor consumes the library from Emasoft/secrets-shield-core releases.
- Route agreed with the library session: vendor a pinned release tag with its vendor tool (a commit sha and a checksum per file are recorded in a pin file), then run the janitor's own tests against it, then delete the janitor's duplicate pattern code. The library tag does not exist yet: its v0.3.0 is a plan, per the library session its full suite showed 10 growth and timing failures at host load 83 to 86, not verified as load-only, and no checksum was published.
- Library issues filed for the janitor shapes: 16 (numeric literals and glyph runs, our issue 410) and 17 (more than 50 percent masked, our issue 402). The held loosening of issue 410 stays in the stash, uncommitted, and is dropped after the library fix lands. Per the library session, issues 13, 14 and 15 are fixed or documented in v0.3.0 and do not block adoption; issue 7 stays open (steps 3 and 4 unbuilt) and blocks only a consumer that relies on those shapes. Known risk: the mid-line pass hides more, so exact-output tests of the janitor may need updating.
- Stash caution: the stash that holds the held loosening also holds an edit of card IRAZ965A, an edit of the env-key usage note and three untracked live-secret cards. Restore or keep those first; only the two shield files are dropped, never the whole stash entry by a bare drop.

## Owner order 2026-12-18 to unify the shield library

Owner, 2026-12-18 (verbatim): i don't care how you do it, but we need to unify the secrets-shield-core library. add to the Emasoft/secrets-shield-repo every feature that the janitor plugin version of it has over the the independent secrets-shield-code repository lib, so we can use the independent lib as a shared dependency and handle all secrets redsctions mantaining one codebase instead of two. Also ensure that the secrets-shield-core lib is using the same database files where we store the redacted secrets, instead of having two separate databases. the tables differences must be merged and the scripts updated. all must migrate to the secrets-shield-core library. the janitor must download it as a dependency and use it in its skills and hooks/mods. In particular the redaction of all tools outputs. I received notifications about tools output that are not redacted, and this should not happens. the janitor must redact all secrets before they enter the context and are read by the agents. all secrets must go in the db. of course partial secrets, like those showing only incomplete tokens or only the last 4 numbers of a credit card, or the beginning of a api key, etc. since those are to be considered as already redacted and not true secrets.

## Plan 2026-12-18

- Wire the current janitor shield first, then swap its pattern code for the library. Order: 0Y3UW1NF, TEP6F3A3, OD5Z90YL with KADV0ZO6, 3GP0D06D, AGOEWF2E, then 2V7OAUPE.
- Error results go through the session.append tool-result door (probed only for a Bash error on 2.1.318); the wiring live probe must cover Bash success, Bash error and MCP results.
- Library adoption gate: the repointed TypeScript and Python shield tests pass, and a comparison shows nothing hidden today becomes visible, except a value cut by more than 50% of its original length; no complete key of any real format may become visible. Vault writes from live redaction need a library API first.
- No mechanism can rewrite thinking, tool_use input or media blocks, or raw files already on disk. Evidence: reports_dev/shield-unify/mechanism.md section 5 and report.md.
- Hold publish run 11 until the guard worker has reported, its diff is reviewed and its tests have run.
- Not covered by wiring alone: no secret is stored in the DB, typed prompts are scanned only with an off-by-default option, the card-number pass does not run, values nested deeper than 12 levels are skipped (TRDD-UBWU9AQC).
- Library session state, its message of 2026-12-18T11:51:23+0100 (not verified): 0.4.0 unpublished, waiting on its user's decision, no green full run, consumers reports-sanitizer, ghbook and claude-auto-allow not confirmed; vault recording, #16 and #17 not implemented and waiting on its user.
- jev-auto-allow already redacts some tool output with the library (inferred from output-redaction.ts and register.tsx).
- The publish hold also covers commits 0e997b8d1 and 59f27524a: partly reviewed, their tests never run.
- 2026-12-18 peer report, not checked here: escape-boundary miss fixed in library commit 8fcc22d on unpushed branch v050, in no release; remaining test comparison still running.
- 2026-12-18 adoption gate is two-way, told to the library session: nothing the janitor's shield hides today may stop being hidden (sole exception: a value cut by more than 50%; no complete key of any real format may become visible, to be shown by a test), and no masked value or ordinary text may become hidden, also right after a written backslash-n or percent escape. A token or key cut by more than 50% of its original length is a false positive (owner) and must not become hidden; only smaller cuts are open, see the bdf6a7e entry. Compare both ways at the library's tag.
- 2026-12-18 peer report, not checked here: library commit ae75a56 (branch v050, unpushed, no tag). Still visible there: glued sk- and hf_ keys, zero-width space, digit-free bearer in escaped JSON, token after a written u-escape, x-escape, colour code or form feed. At adoption adapt tests/test_secret_shield_jwtwide_last_pass.py (redactInto no longer ends with return out).
- 2026-12-18 release 3.12.0 is pending: run 11 failed step 2b on 4 timing tests (TRDD-Z41A13XV). Run 12 is next, at CPU 70 or less. Load is the likely cause, not tested. If run 12 fails the same way, run the card and email test files alone and compare with v3.11.1 before any further run.
- 2026-12-18 adopt bdf6a7e, not ae75a56 (peer report, not checked here). Cuts of more than 50% are decided (owner: false positive). Smaller cuts are open, because the owner's 2026-12-18 order counts incomplete tokens as already redacted with no threshold. The smaller cuts are not a release or adoption blocker meanwhile (main-agent reading, vetoable): hiding one leaks nothing, and the janitor's shield already hides bare ghp_ plus 24 characters and three dots (probed with a fake value; after a written backslash-n it stays visible). Its patterns, pipeline, cookie-context and redact-bridge reruns are still owed.
- 2026-12-18 long key cut by about 70% (fake sk-ant-api03- value, probed): the janitor's shield hides it bare and leaves it visible after a written backslash-n. The bare hiding is a false positive of ours, to fix at adoption. The library (its report) now also hides it after a written escape: that fails the gate. Told the library.
- 2026-12-18 peer report: the library will not change code for long cut keys (its issue 17 is open); it will put the owner's 50% rule to its user. Until then bdf6a7e and later fail the gate for long keys cut below half, after a written escape.
- 2026-12-18 peer report, not checked here: on v050, pipeline, cookie-context, redact-bridge and 13 more test files pass; patterns.test.ts has 810 pass and 11 fail, all time or linearity limits by title, load not shown as the cause.
- 2026-12-18 the cut-value exception in both gate lines applies only to named key formats whose full length is known, and its test covers those formats; a value of a variable-length or unnamed format stays hidden. This narrows the earlier wording 'no complete key of any real format', which no finite test can show.
- 2026-12-18 run 12 failed too (13 tests, TRDD-Z41A13XV). The isolated test run promised above is still owed; no further publish run before it.
- 2026-12-18 the owed isolated run covers the card, email, patterns and known test files; the v3.11.1 comparison is only for patterns.test.ts (TRDD-Z41A13XV).
- 2026-12-18 peer report, not checked here: library commit 53bf961 (v050, unreleased) stops the npmrc-auth-token value at a trailing backslash, so escaped JSON keeps parsing (the Q6LPJTPO npmrc criterion). Compare at the tag.
- 2026-12-18 npmrc pattern: told the library this is not a consumer confirmation. hooks/secret-shield/tests/patterns.test.ts:1898 pins the old pattern text in the rule-order test and must be edited at adoption. Library reports the short case tested in 574b524 (not checked here).
2026-12-18 by the library's report (unchecked): the escaped-quote npmrc miss is fixed locally on v050 (library card OMD9D9I5), unreleased; its npmrc pattern's optional quote is now written (?:\\*["'])? and our rule-list pin needs that form at adoption.
2026-12-19 by the library's report (unchecked): redactAnsi on unreleased v050 still misses a secret written right after an escape sequence with parameters (all but the first letter can stay visible); its KNOWN-MISSES.md lists this and the bare m, K, H and J cases. Test these at adoption.
2026-12-19 correction by the library (unchecked): the remaining redactAnsi miss is not every escape sequence with parameters but a sequence with no final letter of its own, which takes the secret's first letter; also the bare m, K, H and J cases.
- 2026-12-19 library peer (by its report, unchecked): on unreleased v050 the redact family hides a token after a colour code (tested with redactJsonLine, not the bridge op). After a colour code an assignment value and a URL password stay visible through redact; redactAnsi hides those in raw text, not in serialized JSON. Nothing released. Adoption needs both shapes hidden on serialized lines too.
- 2026-12-19 told the library (not the owner's approval, no release confirmation): no objection to its candidate output changes since v0.3.0 or to its link and colour plan, on condition that nothing hidden today becomes visible (the union of both readings) and no key cut over half is newly hidden. Imports at adoption, from the current copy: mark, countOf, addHits, mapStrings, mapJsonLineStrings, MARK_BODY, label, isSecretFile, redact, redactText, redactDeep, redactBlocks, redactJsonLine, withhold, Hits, redactHome. Also check at adoption: glued sk- and hf_ keys, zero-width space, digit-free bearer in escaped JSON, x-escape (status unknown since ae75a56).
- 2026-12-19 condition restored in a follow-up to the library: no masked value and no ordinary text may become newly hidden. The no-objection rests on its descriptions only; no code or test was read.
- 2026-12-19 library asked my recommendation (not an approval or release confirmation), answered from the issue titles only: (A) keep exemptions for 12 (marker already masked) and 14 and 15 only where tests show no real value can hide; the issue 15 template exemption stays reported until the owner says yes; (B) implement the link and colour fix now on a local branch as the union of both readings, with the serialized-line shape checks on this card; a pre-release is fine for testing.
- 2026-12-19 refinement sent to the library after reading the bodies of issues 12 and 14 (not 15, no code or tests): this partly changes the earlier parity acceptance, because both issues describe false positives on text with no secret. Keep 12 exactly as proposed (whole value is the bracketed marker; marker plus more characters stays hidden). Keep 14 only for an unquoted identifier value in a source-language file (quoted literals and unquoted .env or YAML values stay reported). Issue 15 stays hidden until the owner says yes; the library asked its own user the same decision. A position awaiting review: owed before adoption are tests for each exemption and a read of issue 15's body.
- 2026-12-19 library asked about its narrowed issue 14 exemption (its local commit 9f668fd, not read here): key credentials.json, unquoted constant name with an underscore, trailing comma. My answer, conditional and vetoable by the owner: acceptable without my earlier source-language-files-only condition, which I withdrew because redact() takes no path (read in the janitor copy only, not the library). Conditions sent: tests show quoted literals, lowercase values, names with no underscore, other keys, no trailing comma and long or digit-mixed constant-like values stay reported (the figure of about 30 characters is an illustration, not drawn from a real key format); otherwise drop the exemption. This is an exception to the gate that nothing hidden today becomes visible, on the grounds of an owner-ruled false positive. Still owed: the diff of 9f668fd and its tests, and the library's own redact signature.

## Acceptance criterion

- [ ] Before adoption, through the bridge op on serialized JSON lines, each of these is hidden after a terminal code, with made-up values: a whole token, an assignment value, a URL password, a bearer value with the code between Bearer and the value, a YAML value, a coloured key, a token followed by an erase code (grep --color), and a token after ESC ( B. The library peer's v050 results so far were not taken through the bridge op; by its 2026-12-19 reports, assignment, URL password, bearer and erase-code shapes stay visible through redact.
- [ ] Also before adoption, through the bridge op: a token after a bare ESC.
- [ ] Also before adoption, through the bridge op with made-up values: a token after a written u0026, a token after a form feed, and a token split by a BEL-ended link code (the whole token stays hidden). The library peer reported all three still visible on unreleased v050 on 2026-12-19, the last on the jsonl path.
- [ ] Also before adoption: the whole token split by a BEL-ended link code is hidden (library peer correction 2026-12-19: nothing of it is masked today, not only the tail), and colon forms of colour and erase codes are hidden (only semicolon forms were probed).
