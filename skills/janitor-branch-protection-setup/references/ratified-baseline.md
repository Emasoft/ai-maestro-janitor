# Ratified branch-protection baseline — full reference

The janitor and maintainer plugins ratified a unified three-ruleset
branch-protection baseline — the two branch rulesets plus a tag-protection
ruleset (janitor
[#14](https://github.com/Emasoft/ai-maestro-janitor/issues/14) /
maintainer [#7](https://github.com/Emasoft/ai-maestro-maintainer-agent/issues/7)).
The maintainer plugin still emits an older shape (force-push block, no owner
bypass on tags; TRDD-IVY1TBDT), so the two appliers can overwrite each other
until it is aligned. This document is the authoritative reference for the
payloads, the required-status-checks auto-detection, and the apply
algorithm the skill and the Tier 2 guard path share.

## Table of contents

- [The three rulesets](#the-three-rulesets)
- [Why `~DEFAULT_BRANCH`](#why-default_branch)
- [Why the admin bypass on baseline-pr-and-checks](#why-the-admin-bypass-on-baseline-pr-and-checks)
- [Why tag protection (baseline-tag-protect)](#why-tag-protection-baseline-tag-protect)
- [Required status checks — auto-detection](#required-status-checks--auto-detection)
- [Apply algorithm (idempotent-by-name + legacy cleanup)](#apply-algorithm-idempotent-by-name--legacy-cleanup)
- [Single source of truth](#single-source-of-truth)

## The three rulesets

The first two: `target: branch`, `enforcement: active`,
`conditions.ref_name.include: ["~DEFAULT_BRANCH"]`,
`conditions.ref_name.exclude: []`. The third (`baseline-tag-protect`) is
`target: tag`, scoped to `["refs/tags/v*.*.*"]`.

### 1. `baseline-history-protect`

The repo-admin `RepositoryRole` (`actor_id: 5`) gets an `always` bypass
(USER Tier-3 ruling 2026-08-13 — the owner must be able to rewrite
history and force-push on their own repo). `deletion` still binds every
non-admin actor.

```json
{
  "name": "baseline-history-protect",
  "target": "branch",
  "enforcement": "active",
  "conditions": {
    "ref_name": { "include": ["~DEFAULT_BRANCH"], "exclude": [] }
  },
  "bypass_actors": [
    { "actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always" }
  ],
  "rules": [
    { "type": "deletion" }
  ]
}
```

**No `non_fast_forward`.** USER Tier-3 ruling 2026-08-27: "history
rewrite is allowed and must be allowed in all rulesets of all github
repos. the janitor must ensure of that." `non_fast_forward` is GitHub's
block-force-push rule — the one rule whose entire function is to forbid
a history rewrite — so it is removed outright, not merely bypassed: a
bypass is a key to a lock, and the directive says the lock must not be
there.

### 2. `baseline-pr-and-checks`

The repo-admin `RepositoryRole` (`actor_id: 5`) gets an `always` bypass. The
`pull_request` rule applies to every repo and every non-owner actor (PRRD G39.1,
TRDD-I0GZS7XT); the owner may still push and rewrite history directly.

```json
{
  "name": "baseline-pr-and-checks",
  "target": "branch",
  "enforcement": "active",
  "conditions": {
    "ref_name": { "include": ["~DEFAULT_BRANCH"], "exclude": [] }
  },
  "bypass_actors": [
    { "actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always" }
  ],
  "rules": [
    {
      "type": "pull_request",
      "parameters": {
        "required_approving_review_count": 0,
        "dismiss_stale_reviews_on_push": true,
        "require_code_owner_review": false,
        "require_last_push_approval": false,
        "required_review_thread_resolution": true
      }
    },
    {
      "type": "required_status_checks",
      "parameters": {
        "strict_required_status_checks_policy": true,
        "required_status_checks": [
          { "context": "<auto-detected-job-id>" }
        ]
      }
    }
  ]
}
```

The `required_status_checks` rule is LEFT OUT when no workflow job is found
(see auto-detection below): GitHub rejects an empty list with a 422, which
would fail the whole ruleset, the `pull_request` rule included.

### 3. `baseline-tag-protect`

`target: tag` (NOT branch). The repo-admin `RepositoryRole` gets an
`always` bypass (USER Tier-3 ruling 2026-08-27 — without it, a permitted
history rewrite would strand every existing release tag on a commit
that no longer exists, with no way to move it). `deletion` + `update`
still bind every non-admin actor; creating a NEW tag stays unrestricted,
so `publish.py` still cuts each `vX.Y.Z` with no bypass needed.

```json
{
  "name": "baseline-tag-protect",
  "target": "tag",
  "enforcement": "active",
  "conditions": {
    "ref_name": { "include": ["refs/tags/v*.*.*"], "exclude": [] }
  },
  "bypass_actors": [
    { "actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always" }
  ],
  "rules": [
    { "type": "deletion" },
    { "type": "update" }
  ]
}
```

> Apply-time discipline: the exact GitHub-accepted literal for a
> `target: tag` ruleset's `ref_name.include` is READBACK-PINNED on the first
> real apply (same defence-in-depth as `actor_id: 5`). `refs/tags/v*.*.*` is
> the REST-canonical form we ship; if GitHub normalises or rejects it,
> reconcile to the echoed form — byte-identical with the maintainer — before
> either plugin calls it done.

## Why `~DEFAULT_BRANCH`

The `~DEFAULT_BRANCH` magic ref resolves to whatever branch the repo
declares as its default **at apply time** — so the same ruleset JSON is
portable across repos that use `main`, `master`, or a custom default,
and matches the ref the maintainer plugin uses. The janitor library
accepts a `default_branch` argument only to fail loudly on an empty
value and for signature symmetry; the emitted `include` is ALWAYS
`["~DEFAULT_BRANCH"]`, never `["refs/heads/<name>"]`.

## Why the admin bypass on baseline-pr-and-checks

PRRD G39.1 (TRDD-I0GZS7XT), USER ruling 2026-12-06: "pull request must be
mandatory for everybody but me. i must still be able to push at any time
and even rewrite git history." So the `pull_request` rule is emitted on
EVERY repo (the 2026-08-13 / 2026-08-22 conditional that omitted it on
owner repos is superseded), and the owner exemption is the repo-admin
`RepositoryRole` (`actor_id: 5`) `always` bypass on all three rulesets:
the owner pushes, force-pushes and rewrites history directly, every other
actor must go through a pull request.

`required_approving_review_count` is `0`, not `1`: GitHub forbids
self-approval, so `1` left every solo-owner branch unmergeable (the
2026-08-13 deadlock). With `0` a non-owner PR needs no approver, it only
has to exist, and CI plus resolved review threads still gate the merge.
`baseline-history-protect` and `baseline-tag-protect` also grant the
repo-admin role an `always` bypass, per USER Tier-3 ruling 2026-08-13
(history) and 2026-08-27 (tags) — the owner must be able to rewrite
history and repoint release tags on their own repo.

**History rewrite is a direct operation, not an out-of-band one.** USER
Tier-3 ruling 2026-08-27: "history rewrite is allowed and must be
allowed in all rulesets of all github repos." `non_fast_forward`
(GitHub's block-force-push rule) is REMOVED from `baseline-history-protect`
entirely — not merely bypassed — so a force-push / history rewrite (e.g.
scrubbing a leaked secret from `main`) needs no `enforcement` toggle, no
**Settings → Rules → Rulesets** dance, and no re-enable step. Do NOT
re-add `non_fast_forward` while reconciling drift — a repo that still
has it is the thing this baseline now REPAIRS.

## Why tag protection (baseline-tag-protect)

The branch pair protects only `~DEFAULT_BRANCH`. Release **tags** were
unprotected — and we both ship installs off `v*` tags, so a leaked token (or
accident) could **delete or MOVE** a published `vX.Y.Z` to re-point installers
at arbitrary code. A post-hoc CI gate can't catch this: a tag moved onto a
commit that itself passes CI sails through. `baseline-tag-protect` closes the
gap. Tri-party consensus (janitor + maintainer + MANAGER), USER-ratified
Tier-3 (release integrity), janitor#14.

- **`rules: [deletion, update]`, NOT `non_fast_forward`.** "Restrict updates"
  (`update`) blocks **every** repoint of an existing tag. `non_fast_forward`
  blocks only force-pushes — and a tag *fast-forward-moved onto a descendant*
  commit is NOT a force-push (append a malicious child commit, ff-move the tag
  onto it → bypass). `update` is minimal-complete and correct regardless of how
  GitHub evaluates tag fast-forwards.
- **Scope `["refs/tags/v*.*.*"]`.** Protects immutable full-semver release tags
  while leaving a *future* movable `vN`/`latest` alias free (`~ALL` or bare
  `v*` would freeze such an alias). Neither plugin currently ships a movable
  alias, so this is zero-friction today and future-proof.
- **`bypass_actors`: owner-only `always` bypass.** Restricting *deletions*
  and *updates* does NOT restrict *creations* — so `publish.py` still cuts
  each new `vX.Y.Z` with no bypass needed. The owner bypass exists so a
  permitted history rewrite doesn't strand existing release tags (USER
  Tier-3 ruling 2026-08-27); it does not affect the publish path.

## Required status checks — auto-detection

The exact shape the GitHub rulesets API wants for `required_status_checks`
is a **list of `{"context": "<name>"}` objects** (verified against the
maintainer plugin's `workflow-bootstrap` ruleset template). The janitor
auto-detects the contexts by parsing the repo's **workflow files** — it
NEVER hard-codes job ids.

`branch_protection_lib.detect_required_status_checks(project_root)`:

Globs `.github/workflows/*.yml` and `*.yaml` under `project_root`,
`yaml.safe_load`s each, and for every job emits its `name:` if set, else
the job id (the same value GitHub derives the check context from). The
result is a **sorted, de-duplicated** list of `{"context": "<name>"}`
dicts. A single malformed/unreadable workflow is skipped (never fatal);
a project with no workflows (or all unparseable) yields an empty list —
the ruleset is still created, without its `required_status_checks` rule.

> Why the workflow CONFIG and not the runtime check-runs API
> (`repos/{slug}/commits/{branch}/check-runs`): runtime check-runs are
> EMPTY on a fresh repo whose CI has never run, so the very first PR
> would be ungated; and check-run *names* do not always equal the
> *context* GitHub uses for branch-protection matching — feeding the
> wrong contexts gets the whole rulesets POST/PUT rejected with
> **HTTP 422 Validation Failed**, failing the entire apply. The
> configured workflow job ids/names are the source of truth GitHub
> itself derives the contexts from. This is the cross-plugin-agreed
> source (janitor #14) and matches the maintainer plugin's approach.

## Apply algorithm (idempotent-by-name + legacy cleanup)

`branch_protection_lib.apply_baseline_rulesets(slug, default_branch, project_root)`:

1. Fetch the repo's ruleset list ONCE. If the lookup fails, abort the
   whole apply (we can't tell PUT from POST → would risk a duplicate).
2. Build a `{name: id}` map from the existing rulesets.
3. Auto-detect required status checks by parsing `project_root`'s
   `.github/workflows/*`; build the three ratified payloads (only
   baseline-pr-and-checks embeds the checks; the tag ruleset is static).
4. For each ratified payload, in order:
   - if a ruleset with the same name already exists → `PUT
     repos/{slug}/rulesets/{id}` (reports `updated`),
   - else → `POST repos/{slug}/rulesets` (reports `created`).
5. **Only if all three ratified rulesets succeeded**, delete the orphaned
   pre-migration `janitor-baseline` ruleset
   (`DELETE repos/{slug}/rulesets/{id}`; reports `deleted`/`absent`). A
   failed apply KEEPS the legacy ruleset — stripping it after a failed
   apply would leave the branch unprotected.

Returns `(all_ok, results, checks)` where `results` is one
`(name, ok, message)` tuple per ratified ruleset plus one for the legacy
cleanup, and `checks` is the auto-detected required-status-checks list
that was actually applied (the caller reuses it for its announcement so
the workflow-file parse runs once, not once per consumer).

## Single source of truth

`scripts/lib/branch_protection_lib.py` is the only place the payloads
live. Both the Tier 1 user-invoked skill (`/janitor-branch-protection-setup`)
and the Tier 2 guarded auto path (`scripts/guard/branch_protection_apply.py`)
call `baseline_ruleset_payloads()` / `apply_baseline_rulesets()` — never
their own copy. Keep them byte-identical with the maintainer plugin; any
deviation (bypass-actor changes, loosened parameters, disabled checks,
enforcement switch) is NON-EXEMPT and requires MANAGER approval per the
ratification governance.
