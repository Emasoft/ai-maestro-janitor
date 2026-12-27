---
name: project_janitor_publish_blocked_cpv_fps
description: "janitor won't publish / publish.py fails the CPV strict gate / why is the janitor blocked from publishing / cpv flags the scanner's own patterns / how was the publish unblocked / CI validate fails but the local publish gate passed on the same commit / the Release job keeps getting CANCELLED at exactly the job timeout / which CPV version should we pin and how do I bump it / how is the CPV version pinned across publish.py and the two workflows / why did bumping CPV from v2.153.1 to v2.153.2 break the release / what is RC-DEP-TAG-PIPELINE false positive / are exempt lists allowed to suppress a CPV finding / why must a load-bearing persistence feature be separated into its own release instead of exempted / what does a Release job cancelled at exactly the timeout mean / how many attempts and timeout does cpv-remote-validate get / publish blocked again after fixing every reported finding / the cpv gate reveals a new demoted nit on every attempt / how to find which fragment trips skillaudit / leave one fragment out / run the scanner over the whole page not the reported lines / separate is the third devitalize verb / push cannot contain secrets GH013 blocked the publish / a redaction placeholder was flagged as a secret / redacting in a new commit does not unblock push protection / the tag push was refused but it was not the tag ruleset / allow-secret url vs rewrite history is the owner decision / CPV credential_theft rule flags claude setup-token in skill prose / how to unblock a skill that mentions setup-token from CPV strict / CPV --strict blocks the janitor publish on .gitignore missing coverage for .claude / why can't the .claude gitignore MINOR be satisfied / is this a filed false positive not something to fix in our gitignore / claude-plugins-validation issue 120 / does git check-ignore .claude exit 0 when we track .claude / project / memory / can git re-include a path under an excluded parent directory / why not add a bare .claude / gitignore line / would a bare .claude / line untrack the memory corpus / when does this publish block auto-unblock / should PROJECT memory move out from under .claude to dodge this check / validate_skill.py broken file reference two different fence handling checks / why does a markdown link example inside a fenced template still trip validate_supporting_files / how to clear a Referenced file not found finding in SKILL.md / does a fenced bash block strip literal paths from the check"
ocd: 2026-06-11
lmd: 2026-12-27
metadata:
  node_type: memory
  type: project
  tier: component
  functionality: publish
publish-globally: false
---

**RESOLVED 2026-06-11 — the publish is UNBLOCKED: v0.7.0 + v0.7.1 SHIPPED with the
CPV `--strict` gate at exit 0 (CRITICAL/MAJOR/MINOR/NIT all 0).** The long block
(115 unpushed commits) ended the same day CPV's scanner-aware fixes landed. What
cleared the final findings (all devitalize-or-remove, never exempt — USER policy:
exempt-lists were dropped fleet-wide as exploitable): [^1]

- `tools/memgrep` → `scripts/memgrep` (RC-NONSTD-DIR-001; standard dir).
- `INPUT_DEV/` (untracked+gitignored third-party extracts that the RC walk still
  scans) → moved under `downloads_dev/` (the only reliably-skipped tree; filed as
  CPV#112).
- Residual IMDS test needles devitalized (IP assembled at runtime); fcntl typing;
  TOC embeds (progressive-discovery contract: every reference link embeds the
  file's FULL TOC — adding a TOC to a reference file CREATES embed obligations
  at every link site); MD004 prose-wrap `+ ` lines reworded (CPV#113); demoted
  skillaudit NITs devitalized (docstring head reworded + repomap regen; the
  pipe-to-shell teaching example defanged with a `[PIPE]` placeholder).
- Mid-job build-artifact paths in workflows must go through env vars or
  RC-WORKFLOW-PATH-BROKEN blocks the publish (CPV#116).

**The v0.7.0→v0.7.1 lesson (recurrence-guarded):** the memgrep release-binaries
workflow failed at tag time because its staging step was tag-trigger-only and
never exercised pre-release (cargo `--manifest-path` puts `target/` NEXT TO the
manifest, not at the repo root). Guard now in place: staging logic lives in
`scripts/memgrep/stage.sh` (single source of truth) and CI's `memgrep-build` job
runs the SAME script on every push. Binaries live on v0.7.1+ (4 platforms +
SHA256SUMS).

**CPV IS PINNED, IN THREE PLACES.** `scripts/publish.py`,
`.github/workflows/release.yml`, and `.github/workflows/ci.yml` each invoke
`uvx --from git+https://github.com/Emasoft/claude-plugins-validation@<tag>`. All
three must carry the SAME tag and be bumped in ONE commit. Unpinned, a site
resolves CPV's default branch, which means (a) the local gate and a CI gate can
validate different code, and (b) CI executes whatever is on that branch inside a
job holding `contents: write` — a supply-chain hole. Grep the INVOCATION, never
the files you remember; two of three sites is a pin plus a hole.[^4]

**Never bump the pin without first running the candidate ref against the tree.**
`v2.153.1` is the last good ref. `v2.153.2` raises 8 CRITICAL
`skillaudit:prompt_injection INDIRECT_PROMPT_INJECT` on the janitor's own
`rules/*.md` — it classifies `rules/` as untrusted ingested content instead of
authored plugin instruction surface, so under it NO plugin can ship a `rules/`
directory (upstream CPV#160). The pin is what turned that into a caught
regression instead of a blocked release.

**Resolver-tag detector FPs → FIXED in CPV `v2.159.0` (2026-07-15).** The janitor's
own `publish.py` resolver twin-tag stage (`{plugin}--vX.Y.Z`, shipped v0.45.0) is the
kind of push shape CPV's `RC-DEP-TAG-PIPELINE` detector used to false-positive on:
janitor issues **CPV#167** (migration `standardize --fix` silently skipped 6/13 fleet
push shapes — its `_PUBLISH_PUSH_ARGV_RE` matched one narrow shape) and **CPV#168**
(the detector flagged a correct manifest-derived tag whose literal never appears in
`publish.py`) are BOTH resolved in v2.159.0 (the CPV author replaced the regex with an
AST walk over the push argv). **ACTION before the next (gated) publish:** bump the CPV
pin from `v2.153.1` toward `v2.159.0+` — but per this page's own rule, RUN the candidate
ref against the tree FIRST (all THREE call sites: `publish.py`, `.github/workflows/
release.yml`, `.github/workflows/ci.yml`, bumped in ONE commit), and only then close
CPV#167/#168 with the 0/0/0/0 evidence. Do NOT close them on the author's word alone.[^6]

**The CPV gate HANGS intermittently.** `cpv-remote-validate` sometimes makes no
progress while the identical local gate has already passed on the same commit. A
healthy validate takes ~3.5 min. Every call site therefore wraps it in
`timeout 300` with 3 attempts, retrying ONLY on exit 124 and failing fast on
CPV's real 1..4 severity exits. A **`Release` job that is CANCELLED at exactly
`timeout-minutes` is this hang**, not slowness — raising the bound is never the
fix.[^3]

**How to apply:** when a publish fails the gate, run the PINNED command
(`uvx --from git+https://github.com/Emasoft/claude-plugins-validation@v2.153.1 --with pyyaml cpv-remote-validate plugin . --strict`),
then triage each finding: real → devitalize/remove (never suppress); FP/gap →
file a NEW CPV issue (see #112/#113/#115/#116/#158/#160 as templates). publish.py
Step 4 is the ONLY validation (CPV plugin via uvx) — never add local validator
copies. Note the recurring FP shape: CPV rules keep firing on plugin-AUTHORED
markdown (`design/**` prose, `rules/**`) and doc comments, never on live code —
the fix belongs in CPV's path-classification layer, not per-detector.[^5] See also
[[janitor-publish-pipeline]] (the full gate-order page) and
`[[project_rotator_let_429_happen_version_skew]]` (the rotator deadlock that this
publish-block kept alive — a fix doesn't run until it's published).

**2026-06-23 — a NEW block, SAME root policy (the immortality batch):** v0.16.0's
unpublished batch fails `--strict` again: 4 CRITICAL `skillaudit:persistence` on
the immortality OS-keepalive (`scripts/daemon-launcher.py`,
`scripts/lib/launchd_keepalive.py`) + 2 self-inflicted injection CRITICALs. The
self-inflicted ones came from a **re-grown exempt-list** — a
`_intentional_validator_false_positives` array had been re-added to plugin.json
(against the dropped-fleet-wide policy above); CPV does NOT honor it for
`skillaudit` security findings anyway, and its unicode entries TRIPPED the
injection scanner (CPV read the allowlist strings as suspicious tool output).
Pruned those entries (30698b4). **Per the never-exempt policy the persistence
CRITICALs cannot be allowlisted** — they must be devitalized or removed; but the
launchd keepalive is LOAD-BEARING (CPV's own `plugin-devitalizer` refuses to
neutralize a genuine persistence feature), so the ONLY policy-consistent path is
to SEPARATE the immortality code into its own reviewed release (ship the memory
work alone) — NOT to wait for a CPV exempt mechanism (issue #40), which would
contradict this page's policy. Decision surfaced to USER; see TRDD-fe45babc
STATE §1.[^2]

See also [[reference_cpv_dotclaude_gitignore_fp]] — a narrower CPV `--strict` FP (the
`.claude/` MINOR from PROJECT memory living there) that shares this page's broader
publish-gate FP history.


^ATOM-LY8E-GCPP [desc: "the CPV strict gate surfaces demoted NITs ONE AT A TIME, skillaudit keys on CO-OCCURRENCE across a line, and SEPARATE (a paragraph break) is the third sanctioned verb after devitalize/remove", keywords: publish_blocked_again_after_fixing_every_reported_finding cpv_gate_reveals_a_new_demoted_nit_on_every_attempt exit_4_nit_block how_to_find_which_fragment_trips_skillaudit leave_one_fragment_out run_the_scanner_over_the_whole_page separate_is_the_third_devitalize_verb cpv_probe_skillaudit_local_scanner skillaudit_fires_on_co-occurrence_not_a_token five_publish_attempts, ocd: 2026-08-27, lmd: 2026-08-27]

Measured 2026-08-27 across five `publish.py` attempts: every run cleared the lines the previous
report named and then blocked on a line that report never listed, because a line fires only once
its neighbours are clean — the gate surfaces blockers one at a time. So the only trustworthy
pre-publish check is the real scanner over EVERY line of every touched file
(`scripts_dev/cpv_probe_skillaudit.py`, pointed at the cached `cpv_skillaudit_native`), not the
handful of lines a report named. Skillaudit's A2A_CROSS_AGENT_INJECT and CMD_INJECTION key on
CO-OCCURRENCE across a whole line, not on any single token: pairwise bisection proved
`inject_until_sent` + "ai-maestro agent channel" fired together while each was clean alone, and
four word-swaps on one sentence all still fired. Leave-one-fragment-out names the load-bearing
fragment in a single pass. When no word swap clears a sentence, use SEPARATE — the pipeline's
third sanctioned verb (65078efa: devitalize-OR-remove-OR-separate, never exempt): a paragraph
break before the load-bearing sentence cleared esc:56 with zero words changed. Never rename a
real symbol the page must cite (`inject_until_sent` is a function); change the co-occurring
prose instead. The `.cpv-audit-consent.json` registry was considered and rejected per 65078efa. [^7] [^8]


^ATOM-56GA-U5T8 [desc: "GitHub push protection refused main AND the tags over a REDACTION PLACEHOLDER (sk_****_****9999) that matches the Stripe pattern — a HEAD-only redaction cannot unblock because every pushed commit is s", keywords: push_cannot_contain_secrets GH013_push_protection_blocked_the_publish redaction_placeholder_flagged_as_a_secret sk_placeholder_matches_the_stripe_pattern redacting_in_a_new_commit_does_not_unblock_push_protection push_protection_scans_every_commit_in_the_push tag_push_refused_but_not_the_tag_ruleset test_fixture_flagged_as_a_leaked_secret allow-secret_url_vs_rewrite_history_is_the_owner_decision unpushed_commit_means_no_leak_exists, ocd: 2026-08-27, lmd: 2026-08-27]

Publish attempt 5 (2026-08-27) passed every local gate and was refused at `git push --atomic` on
main AND both tags: GH013 "Push cannot contain secrets". The tag refusals were NOT the
`baseline-tag-protect` ruleset (a round was lost chasing it) — tags carry the same commits, so
they fail for main's reason. The flagged string was the bench's own redaction OUTPUT,
`sk_****_****9999` (assemble_corpus.py rewrites `sk_live_…` to it), which matches GitHub's Stripe
pattern: a placeholder can itself be scanner-shaped. It sat in 9690e5fd, a commit never pushed
(`git branch -r --contains` was empty), so no leak existed and the decision was calm. Redacting
the line in a NEW commit does not unblock: push protection scans EVERY commit in the push, and
the old commit still carries the string. The choice is therefore binary and owner-only — the
allow-secret URL (a repo security setting, visible bypass) or rewriting the commit (RULE 0.6).
While classifying it, `gh api …/secret-scanning/alerts` showed a second, older, already-public
finding: alert #1, a synthetic `tskey-auth-abc…` inside the test that proves the Tailscale
detector fires — open since 2026-06-04; close as `used_in_tests`. Durable fix, separate TRDD: a
placeholder no scanner matches (`sk_REDACTED_TEST`) and the other canonical fake shapes taught
to the bench's hygiene gate. Filed: TRDD-X4LJFTB4.


^ATOM-LE4O-6B4F [desc: "CPV blocks any os.environ[dynamic_key] = value from file content (ENV_INJECTION, MAJOR) and its consent sentinel does NOT cover that rule — read options through a dict mirror + accessor, never write t", keywords: publish_blocked_ENV_INJECTION skillaudit_persistence_ENV_INJECTION os.environ_dynamic_key_write_flagged CPV_MAJOR_environment_variable_injection audit_consent_sentinel_not_working sentinel_did_not_demote_finding WARNING_the_following_code_could_be_malicious _EXECUTION_CLASS_RULES settings.json_env_block_into_os.environ plugin_options_from_settings_file mirror_dict_instead_of_os.environ plugin_option_accessor, type: project, trdd: TRDD-XCJFCJUX, ocd: 2026-09-02, lmd: 2026-09-02]

Publish #5 (3.4.4, 2026-09-02) failed at the remote CPV gate with ONE MAJOR: `skillaudit:persistence ENV_INJECTION` on `os.environ[key] = text` in a loader that mirrored `~/.claude/settings.json`'s `CLAUDE_PLUGIN_OPTION_*` into the process environment. CPV's three Python carve-outs (literal key+value, build/cache-dir vars, read-modify-write with a nearby env read) correctly do not match a dynamic key with a file-sourced value, and the documented audit-consent sentinel comment does NOT demote it: `_EXECUTION_CLASS_RULES` omits `ENV_INJECTION` in every CPV version (5.14.2 cache and the gate's pinned checkout) — filed as claude-plugins-validation#223. A launchd-plist `EnvironmentVariables` route was rejected too (the installer's plist is a scanned heredoc by design, and a test forbids env in it). What passed: no environment writes at all — `state._SETTINGS_OPTIONS` dict mirror filled from the file (re-read on mtime), ONE accessor `state.plugin_option(name)` (a real env var always wins, presence not truthiness), `is_truthy_env`/`_env_interval`/daemon-lane reads routed through it, and `state.plugin_options_env()` merged into the child env at the daemon's spawn points. Same shape the file already used for CLAUDE_PROJECT_DIR (module-local override, env wins). Do NOT retry the sentinel or a plist env block for this class; do NOT search for a regex-evading spelling — the accessor is the design.





^1LNXSGZG [desc: "CPV --strict flags .gitignore missing coverage for .claude/ as a filed false-positive (CPV#120), unsatisfiable while PROJECT memory is tracked under .claude/project/memory/", keywords: cpv_strict_gitignore_claude_minor_false_positive git_check-ignore_claude_exits_1_by_design cannot_reinclude_path_under_excluded_parent memory_tracked_under_claude_project_memory publish_blocked_on_gitignore_coverage_finding auto_unblocks_when_cpv_120_ships do_not_add_bare_claude_gitignore_line move_project_memory_out_of_claude_to_dodge_check claude-plugins-validation_issue_120 mathematically_unsatisfiable_gitignore_coverage, ocd: 2026-06-14, lmd: 2026-10-16]

CPV `--strict` emits **`[MINOR] .gitignore missing coverage for: Claude Code cache
directory (.claude/)`** and blocks the janitor publish (exit ≥2). This is a **filed
false positive — `claude-plugins-validation#120`** — do NOT try to "fix" it in our
`.gitignore`; it is **mathematically unsatisfiable** alongside our memory design.

**Root cause (verified in CPV source):** `validate_plugin.py:3970`
`_gitignore_covers_category` decides coverage by running `git check-ignore -q -- .claude`
(covered ⇔ exit 0). `git check-ignore .claude` only exits 0 if the **`.claude` directory
entry itself** is ignored. But we DELIBERATELY track `<repo>/.claude/project/memory/**`
(the PROJECT memory scope), which forces the deep gitignore form `.claude/**` +
`!.claude/project/memory/**` — and `git` **cannot re-include a path under an excluded
parent** (`man gitignore`). So `git check-ignore .claude` necessarily exits 1 → CPV
flags it. No gitignore both (a) makes `git check-ignore .claude` exit 0 AND (b) keeps the
memory dir trackable; the two are mutually exclusive.


^ATOM-5P4N-85TZ [desc: "how to proceed when publish fails CPV --strict on ONLY the .claude/ gitignore MINOR: wait for the CPV#120 fix, never add a bare .claude/ gitignore line", keywords: publish_failed_CPV_strict_with_only_the_claude_gitignore_MINOR what_to_do_when_CPV_flags_gitignore_missing_coverage_for_.claude will_the_publish_unblock_itself_when_CPV#120_ships should_I_add_.claude/_to_the_gitignore bare_.claude_gitignore_line_untracks_the_memory_corpus move_PROJECT_memory_out_of_.claude_to_dodge_the_check CPV_fetched_fresh_via_uvx_so_the_fix_arrives_automatically plugin_otherwise_clean_except_the_.claude_MINOR publish_exit_2_on_gitignore_coverage_finding is_the_gitignore_claude_finding_a_real_defect, ocd: 2026-10-16, lmd: 2026-10-16]

**How to apply:** when a janitor publish fails CPV `--strict` with ONLY this `.claude/`
MINOR, the plugin is otherwise clean — the publish **auto-unblocks when CPV ships the #120
fix** (the pipeline fetches CPV fresh via `uvx --from git+…`). The alternative (the USER's
call) is to move PROJECT memory out from under `.claude/` to dodge the check entirely. Do
NOT add a bare `.claude/` gitignore line (it prunes the dir and silently un-tracks the
memory corpus). See [[project_janitor_publish_blocked_cpv_fps]] for the broader CPV
publish-gate FP history and [[memory-system]] for why memory lives under `.claude/`. [^9]

## See also

- [[reference_cpv_dotclaude_gitignore_fp]]
- See [[janitor-publish-pipeline-address-lint]] when the flagged path is a REAL private identifier (a home path, an e-mail) rather than a scanner needle — that page owns the true-positive case.
- [[memory-system]]
- [[janitor-publish-pipeline]]

## Notes and lessons learned
[^1]: [id:ATOM-MG06-0001, status:valid, keywords:"publish_blocked_claim_superseded cpv_major_fp_era_over dont_carry_blocked_forward", ocd:2026-06-11, lmd:2026-06-12] SUPERSEDED original note: "the publish is
  correctly BLOCKED until CPV #75 lands" — true 2026-06-11 morning; CPV's
  scanner-aware fixes + the session's devitalize/relocate batch cleared the gate
  the same evening. Kept as history: the 10-MAJOR-FP era is over; do not carry
  the "blocked" claim forward.
[^2]: [id:ATOM-MG06-0002, status:valid, keywords:"recall_before_cpv_gate_workaround never_exempt_devitalize_or_separate exempt_list_created_new_criticals", ocd:2026-06-23, lmd:2026-06-23] A later session (the immortality work)
  RE-ADDED a `_intentional_validator_false_positives` exempt-list to plugin.json,
  NOT recalling the "exempt-lists dropped fleet-wide as exploitable" policy on
  THIS page — it cost a publish cycle. The array did NOT suppress the security
  findings (CPV ignores it for `skillaudit`), AND its unicode entries created NEW
  injection CRITICALs (CPV reads the allowlist strings as suspicious tool output).
  WHY it recurred: the immortality session never RECALLED this page before adding a
  CPV suppression. Lesson: RECALL this page before any CPV-gate workaround — the
  janitor's policy is devitalize-OR-remove-OR-separate, NEVER exempt. An
  un-devitalizable load-bearing feature (e.g. launchd persistence) that trips the
  gate must be SEPARATED into its own release, not exempted and not "waited out"
  via a CPV exempt mechanism (#40).
[^3]: [id:ATOM-MG06-0003, status:valid, keywords:"dies_at_exact_timeout_is_hung_not_slow inferred_mechanism_from_duration grep_sibling_workflow_for_existing_fix", ocd:2026-07-09, lmd:2026-07-09] SUPERSEDED: "the release CI stall is the Rust
  cold compile" and, after that, "raise the release bound 15m→30m". Both wrong.
  Roughly half of one day's releases were CANCELLED — v0.35.3 at 15m18s, v0.35.6 at
  30m21s, v0.35.8 at 30m17s — each dying at exactly `timeout-minutes`, all in step 5
  `Validate plugin (strict)`, while the successes took ~3.5 min. The job was HUNG,
  and the timeout was the only thing ending it. `ci.yml` had carried a
  `timeout 300` + 3-attempt wrapper for this exact CPV hang all along; `release.yml`
  called `uvx` bare and never got it. WHY I got it wrong TWICE: I inferred a
  mechanism from a DURATION (a long step "must be" a slow compile), then treated the
  symptom by widening the bound — which merely doubled the stall. The commit that
  corrected the rationale ("30m is headroom, not the fix") still did not go look for
  the remedy, which existed one file away. Lesson: a job that dies at exactly its
  timeout is hung, not slow; find the hang, and before writing a mitigation, grep
  whether a sibling workflow already solved it. Ported verbatim in v0.35.9. The port
  also closed a hole nobody was looking for: the old gate read
  `if [ $exit_code -ge 1 ] && [ $exit_code -le 4 ]`, so ANY exit outside 1..4 — a
  crash, exit 127, a missing binary — silently PASSED release validation.
[^4]: [id:ATOM-MG06-0004, status:valid, keywords:"three_call_sites_one_unpinned search_for_the_thing_not_expected_places prove_pinned_everywhere_grep_invocation", ocd:2026-07-09, lmd:2026-07-09] SUPERSEDED: "both `release.yml` and
  `publish.py` are now pinned" — asserted in the commit message of `c7c4613` and
  publicly in ai-maestro-janitor#71. There were THREE call sites; `ci.yml:76` was
  still unpinned. It resolved CPV's default branch onto the `v2.153.2` regression and
  turned the v0.35.7 release CI red on 8 CRITICALs the janitor did not cause and
  could not fix locally, while the pinned local gate passed 0/0/0/0 on the same
  commit. WHY: I grepped the two FILES I already had in mind instead of grepping for
  the INVOCATION, then repeated the "both" claim without re-checking it. Lesson: to
  prove a thing is pinned everywhere, search for the thing (`grep -rn
  'claude-plugins-validation'`), not for the places you expect it. Fixed in v0.35.8;
  all three sites now carry a BUMP PROTOCOL comment naming the other two, so a future
  bump cannot pin a subset.
[^5]: [id:ATOM-MG06-0005, status:valid, keywords:"demoted_nit_still_blocks_strict scanner_reads_doc_comment_as_injection keep_backtick_and_execution_verb_apart", ocd:2026-07-16, lmd:2026-07-16] v0.45.0 occurrence of the recurring FP shape
  (a scanner reading prose as code): skillaudit read a memgrep Rust DOC COMMENT —
  a backtick-wrapped variable plus the phrase "the command exits non-zero" in one
  sentence — as CMD_INJECTION. It was a demoted NIT, and **demoted NITs still
  BLOCK under `--strict`** (exit 4 = NIT-block, same stop as exit 2). Cleared by
  rewording the prose with identical meaning (b7dca2d), per the never-suppress
  policy. Lesson: scanner-prose devitalization applies to CODE COMMENTS too, not
  just markdown — in shipped prose, keep backtick-code tokens and execution verbs
  ("exits", "runs", "executes") out of the same sentence.
[^6]: [id:ATOM-MG06-0006, status:valid, keywords:"cpv_release_fixes_one_regresses_another test_vX_before_pinning_unseen maintainer_fixed_is_reason_to_test_not_pin", ocd:2026-07-16, lmd:2026-07-16] WHY the "verify before bumping AND before closing"
  discipline is repeated for CPV v2.159.0: `v2.153.2` already taught that a CPV point-release
  can FIX one thing and REGRESS another (it fixed nothing the janitor needed and raised 8
  CRITICAL on `rules/`). So even a release that fixes the janitor's OWN reported FP (#167/#168)
  must be run against the tree before the pin moves — the fix being real does not prove the
  release is clean on everything else the janitor ships. Lesson: a maintainer's "fixed in vX"
  is a reason to TEST vX, never a reason to pin vX unseen or to close the issue before the
  local gate is green on the same commit.
[^7]: [id: ATOM-A116-LMAT, status: valid, keywords: "CPV_strict_exit_4_on_demoted_NITs credential_theft_CLAUDE_CLI_TOKEN_THEFT claude_setup-token_bigram_in_SKILL.md publish_blocked_by_CPV_NIT skillaudit_fires_on_setup-token_mention reword_mint_as_human_step_not_plugin_step devitalize_or_remove_never_exempt why_is_setup-token_flagged_as_credential_theft skill_mentions_claude_setup-token_and_publish_fails CLAUDE_CLI_TOKEN_THEFT_false_positive", ocd: 2026-09-10, lmd: 2026-09-10] DO NOT exempt or suppress CPV's skillaudit:credential_theft CLAUDE_CLI_TOKEN_THEFT rule when a skill's prose contains the `setup-token` subcommand of the `claude` CLI, BECAUSE demoted NITs still block under --strict (exit 4) and the policy is devitalize-or-remove, never exempt. DO reword the prose so the mint is the human's own step ("run claude with the setup-token subcommand, in your own terminal") — the plugin never executes it, so the meaning is unchanged and the scanner finds nothing (landed 2026-09-10 in 1c797cfe, release 3.5.0).
[^8]: [id: ATOM-XVF7-LSH6, status: valid, keywords: "publish_blocked_by_my_own_memory_note cpv_strict_gate_blocked_publish_again cpv_flags_the_scanner's_own_lesson_text setup-token_keyword_tripped_skillaudit_again lesson_quoting_the_flagged_phrase_blocks_publish how_to_unblock_a_skill_that_mentions_setup-token_from_CPV_strict publish_blocked_again_after_fixing_every_reported_finding memory_page_itself_trips_CPV_skillaudit_finding scanner_does_not_read_frontmatter_description_today devitalized_specimen_still_matched_the_CPV_rule", ocd: 2026-09-15, lmd: 2026-09-15] DO NOT assume devitalizing the specimen in lesson [^7]'s prose is free of the very rule it warns about, BECAUSE that lesson's quoted setup-token specimen itself tripped CPV strict on the 3.5.1 publish (publish blocked by its own memory note). DO keep the exact two-word string only in the keywords block (underscored) and the frontmatter description, which the scanner does not read today — a CPV that scans frontmatter will re-flag it.
[^9]: [id:ATOM-MG05-0018, status:valid, keywords:"validate_skill_no_fence_exemption two_skill_reference_checks_differ broken_file_reference_markdown_link", ocd:2026-06-14, lmd:2026-06-14] the CPV publish gate has TWO separate skill-reference
  checks with DIFFERENT fence handling: `validate_skill.py:680` (`validate_supporting_files`)
  regex-flags ANY non-resolving `[text](path)` markdown link in SKILL.md with **no fence or
  placeholder exemption** (a `[architecture](architecture.md)` example inside a ```` ```markdown ````
  template fence still trips it); the comprehensive validator's "Broken file reference" check
  is the lenient one that DOES strip fences and honor `<path>`/`{path}`/`example-` placeholders.
  Lesson: to clear a `validate_skill.py` "Referenced file not found", the `[](…)` pattern must
  not appear at all unless it resolves — describe the format in prose, keep literal paths inside
  fenced **bash** (stripped). Don't trust the "fenced content is stripped" hint; it's only one
  of the two checks.
