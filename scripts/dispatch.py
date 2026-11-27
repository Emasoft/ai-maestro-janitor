#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""Cron-fire entry point for the janitor heartbeat — Python port of dispatch.sh.

Invoked by the CronCreate heartbeat armed by /janitor-arm. Each fire is a
fresh user turn inside the running Claude Code session: the cron prompt
shells out to this script, captures stdout, and surfaces any drift lines
to the model. Exits silently with no output when nothing is drifting.

Behavior:
  1. If rate-limited.flag exists, emit a single [janitor-resume] line and
     clear the flag. The cron fire itself proves the API is reachable
     again, so the model treats the line as a cue to resume the prior task.
  2. If the heartbeat cron is approaching its 7-day auto-expiry, emit a
     single [janitor-renew] line so Claude re-runs /janitor-arm before the
     cron dies. The skill is idempotent.
  3. Otherwise run each drift detector in --one-shot mode, respecting its
     configured internal cadence via per-detector last-run state files.
  4. Emit only new findings — the detectors' seen-files handle dedupe.

State:
  $PROJECT_ROOT/.janitor/state/rate-limited.flag
  $PROJECT_ROOT/.janitor/state/rate-limited-since.ts
  $PROJECT_ROOT/.janitor/state/last-run-<detector>.ts
  $PROJECT_ROOT/.janitor/state/heartbeat-armed-at.ts   # written by /janitor-arm
  $PROJECT_ROOT/.janitor/state/heartbeat-renew-seen.txt

Exit code: 0 on normal completion (including no drift). Non-zero only on
unrecoverable errors.
"""

from __future__ import annotations

import contextlib
import filecmp
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE / "lib"))
# `_HERE` itself (scripts/) — memory_dispatch_claim.py lives there, a sibling of this
# file rather than under lib/. Explicit, not relying on Python's "script's own dir"
# auto-insert (this file is always run as __main__ today, but the import must not
# depend on that staying true).
sys.path.insert(0, str(_HERE))

# The cache-version PARENT — the dir that holds every cached `<version>/` of the
# janitor (the same dir the dispatcher-stub's PLUGIN_CACHE_ROOT points at). This
# dispatch.py lives at `<cache-parent>/<version>/scripts/dispatch.py`, so two
# parents up from `scripts/` is the version-list root the C4 rollback decision
# (`_phase_crash_loop_rollback`) reasons over. Overridable for tests via
# JANITOR_CACHE_PARENT so no test touches the real ~/.claude cache tree.
_PLUGIN_CACHE_PARENT = Path(os.environ.get("JANITOR_CACHE_PARENT") or str(_HERE.parent.parent))

import bg_session  # noqa: E402  -- TRDD-JM1U649N recursion guard
import dedupe  # noqa: E402
import findings_ledger  # noqa: E402  -- the quiet heartbeat's pull-model sink
import global_state as gs  # noqa: E402
import issue_codes_gen  # noqa: E402  -- registered issue codes + severities (.janitor.toml ignore gate)
import memory_dispatch_claim  # noqa: E402  -- TRDD-LDSCQ0NU relay-time claim-pool gate
import memory_scopes  # noqa: E402  -- shared project_slug rule (TRDD-6P0KUSO9 transcript resolution)
import session_liveness  # noqa: E402  -- SSOT for the `FIRED rearm → iterm` evidence parse
import state  # noqa: E402
import tickets  # noqa: E402  -- janitor#326 open-ticket lookup for the quiet filter
import token_meter as tm  # noqa: E402  # F1 reload-churn guard shared predicate (TRDD-Z582IKIR)
import user_intent  # noqa: E402  -- TRDD-6P0KUSO9 recently_interrupted cooldown check
import version_update_lib as vu  # noqa: E402  # C4 auto-rollback decision (TRDD-T198DT1W)

# Detector roster: (name, default cadence in seconds, env-var override).
# Order matches dispatch.sh — detectors with shorter cadences run first
# only because that order is human-readable (cadence is enforced
# per-detector via last-run files, not by ordering).
_DETECTORS: list[tuple[str, int, str]] = [
    ("pr-reconciler", 900, "CLAUDE_PLUGIN_OPTION_PR_RECONCILER_INTERVAL"),
    # ci-status: after a push, watch the pushed commit's CI and emit a drift line (notify
    # the main Claude) if it failed. Short cadence so a failure surfaces within ~1 heartbeat
    # of CI completing; cheap no-op (one `git rev-parse`) when the pushed SHA is already
    # resolved. FULL mode only. Opt-out CLAUDE_PLUGIN_OPTION_CI_STATUS_ENABLED (TRDD-AKH7JRAA).
    ("ci-status", 60, "CLAUDE_PLUGIN_OPTION_CI_STATUS_INTERVAL"),
    ("worktree-janitor", 900, "CLAUDE_PLUGIN_OPTION_WORKTREE_JANITOR_INTERVAL"),
    ("trdd-drift", 3600, "CLAUDE_PLUGIN_OPTION_TRDD_DRIFT_INTERVAL"),
    ("trdd-reminder", 14400, "CLAUDE_PLUGIN_OPTION_TRDD_REMINDER_INTERVAL"),
    ("report-to-trdd-drift", 21600, "CLAUDE_PLUGIN_OPTION_REPORT_TO_TRDD_INTERVAL"),
    # trdd-state-reconciliation cross-checks a TRDD's CLAIMED column against the
    # GROUND TRUTH of whether its code is in a released tag (TRDD-15ECPBSA).
    # Board drift is SLOW (a TRDD ships, the column lags) and the check runs
    # `git log` + `git tag --contains`, so a DAILY cadence is right — frequent
    # enough to surface a shipped-but-open TRDD within a day, rare enough that
    # the git work is negligible. SURFACE-ONLY (report + drift line; mutates no
    # TRDD); per-(TRDD,verdict) seen-file dedupe avoids re-nagging.
    ("trdd-state-reconciliation", 86400, "CLAUDE_PLUGIN_OPTION_TRDD_RECONCILIATION_INTERVAL"),
    # trdd-cross-card-blindspot: the sibling of trdd-state-reconciliation that
    # judges cards AGAINST EACH OTHER instead of against the tree — flags OPEN
    # cards that cite the same `external-refs:` issue without citing each other
    # (TRDD-XFPOAF2I). Board-hygiene, slow-moving; daily cadence.
    ("trdd-cross-card-blindspot", 86400, "CLAUDE_PLUGIN_OPTION_TRDD_CROSS_CARD_BLINDSPOT_INTERVAL"),
    # global-chore-blackout: alarm when a live ai-maestro server suppresses the janitor
    # daemon but has not absorbed the chores it displaced (ai-maestro#111). HOURLY — the
    # condition changes on the scale of days and the check is a few file stats, so a
    # tighter cadence buys nothing; the detector itself dedupes to one line per day.
    ("global-chore-blackout", 3600, "CLAUDE_PLUGIN_OPTION_GLOBAL_CHORE_BLACKOUT_INTERVAL"),
    # claimed-chore-stale: the MIRROR of the line above (TRDD-6CRC9SQQ item 1). Blackout
    # watches the chores the server did NOT claim; this watches the ones it DID and then
    # stopped running — the case `daemon_watchdog` is silent on by design, and the shape of
    # janitor#221's 3.7-day rotator wedge. Same hourly cadence and same reasoning: a few
    # file stats, a condition that moves on the scale of hours-to-days, one line per day.
    ("claimed-chore-stale", 3600, "CLAUDE_PLUGIN_OPTION_CLAIMED_CHORE_STALE_INTERVAL"),
    ("task-pr-mismatch", 1800, "CLAUDE_PLUGIN_OPTION_TASK_PR_MISMATCH_INTERVAL"),
    ("stale-task", 1800, "CLAUDE_PLUGIN_OPTION_STALE_TASK_INTERVAL"),
    ("dirty-tree", 300, "CLAUDE_PLUGIN_OPTION_DIRTY_TREE_INTERVAL"),
    # stale-index-lock: self-clear an orphaned .git/index.lock left behind by a
    # SIGKILLed/OOM-killed writer (janitor#245 follow-up) — the only production
    # caller of git_utils.clear_stale_index_lock. 5-minute cadence matches the
    # default min-age threshold so a genuinely stale lock clears on its first
    # eligible beat.
    ("stale-index-lock", 300, "CLAUDE_PLUGIN_OPTION_STALE_INDEX_LOCK_INTERVAL"),
    ("subagent-report", 3600, "CLAUDE_PLUGIN_OPTION_SUBAGENT_REPORT_INTERVAL"),
    ("version-update", 300, "CLAUDE_PLUGIN_OPTION_VERSION_CHECK_INTERVAL"),
    ("trashcan-purge", 86400, "CLAUDE_PLUGIN_OPTION_TRASHCAN_PURGE_INTERVAL"),
    # reports-purge runs daily (S8, TRDD-LCO8229M): it only caps the seen-files, which matter at
    # hundreds of lines. TRDD-KSUIEPTQ: it no longer touches reports/ (git-tracked project
    # content) or reports_dev/.
    ("reports-purge", 86400, "CLAUDE_PLUGIN_OPTION_REPORTS_PURGE_INTERVAL"),
    # screenshot-purge runs hourly: 72h is the default age threshold so a
    # 1h cadence catches expiries promptly AND re-probes free disk while
    # the user is mid-task. TRDD-KSUIEPTQ: it purges reports_dev/<component>/screenshots/ only,
    # never reports/. Skipped silently when no such dir exists, which is the common case on
    # non-UI projects.
    ("screenshot-purge", 3600, "CLAUDE_PLUGIN_OPTION_SCREENSHOT_PURGE_INTERVAL"),
    # runaway-file-growth runs hourly (TRDD-XM3FPJC0): a balloon takes hours or days to
    # matter, and the detector walks a filesystem tree — a tighter cadence would make it
    # the FS churn it exists to report. Silent no-op when the scan roots are absent.
    ("runaway-file-growth", 3600, "CLAUDE_PLUGIN_OPTION_RUNAWAY_FILE_GROWTH_INTERVAL"),
    # v0.4.0 additions:
    ("remote-credentials", 3600, "CLAUDE_PLUGIN_OPTION_REMOTE_CREDENTIALS_INTERVAL"),
    # env-secret-on-disk (janitor issue #354): the live secret values of THIS session's environment, searched as
    # exact bytes in the folders agents write to. Hourly; each fire is bounded: a soft budget (256 MiB, 60 s; trash 64 MiB, 15 s)
    # and a hard read bound (75 s main, 25 s trash, checked between chunks, so a 256 MiB file cannot run a pass past the 120 s
    # detector timeout). One pass at a time per project; a covered modification-time range is read newest first, so a backlog
    # drains over several fires.
    ("env-secret-on-disk", 3600, "CLAUDE_PLUGIN_OPTION_ENV_SECRET_ON_DISK_INTERVAL"),
    ("stale-stash", 86400, "CLAUDE_PLUGIN_OPTION_STALE_STASH_INTERVAL"),
    # The two GitHub notification chores. ALWAYS ON since the 2026-08-02 owner directive
    # ("must be a chore executed always by the janitor. no need to enable it") — the
    # opt-in sentinel and the session Monitor that used to gate them are both retired.
    # Each one's FIRST fire on a project is silent (it adopts the current state as its
    # baseline), so going always-on cannot dump a backlog into context.
    #
    # github-issues-watch (TRDD-2KQQAEPP): NEW issues / NEW comments on THIS project's own
    # tracker. 30-min cadence: issues do not churn every 5 min, and each due fire costs a
    # `gh` call.
    ("github-issues-watch", 1800, "CLAUDE_PLUGIN_OPTION_ISSUES_WATCH_INTERVAL"),
    # gh-reply-watch: REPLIES to threads THIS project opened, on ANY repo — a different
    # question from the line above, and a different mechanism (it drives the one-shot
    # gh_notify_poll.py). It replaces a session-scoped `Monitor` loop that died on every
    # restart and compaction and had to be re-armed by hand; the heartbeat cannot forget.
    # 15 min sits far above GitHub's `X-Poll-Interval: 60` floor, and the heartbeat tier
    # bounds it further.
    ("gh-reply-watch", 900, "CLAUDE_PLUGIN_OPTION_GH_REPLY_WATCH_INTERVAL"),
    ("nested-git-safety", 3600, "CLAUDE_PLUGIN_OPTION_NESTED_GIT_SAFETY_INTERVAL"),
    ("tracked-ignored", 3600, "CLAUDE_PLUGIN_OPTION_TRACKED_IGNORED_INTERVAL"),
    # Runs alongside tracked-ignored and asks the question that one PRESUPPOSES: is the class
    # covered at all? (TRDD-6WM4BFKF). Hourly, because the answer only changes when .gitignore
    # or the index does, and the finding is preventive rather than urgent.
    ("gitignore-coverage", 3600, "CLAUDE_PLUGIN_OPTION_GITIGNORE_COVERAGE_INTERVAL"),
    # repo-state (TRDD-DG2V7D5P): branch ahead/behind origin + default-branch commits not
    # covered by a release tag. Hourly — a few git subprocess calls per fire, the condition
    # moves on the scale of hours, and the detector dedupes on (tag, count) so the same
    # state does not re-nag; a tighter cadence buys nothing.
    ("repo-state", 3600, "CLAUDE_PLUGIN_OPTION_REPO_STATE_INTERVAL"),
    # marketplace-refresh (per-session detector) RETIRED 2026-09-17: it ran
    # `claude plugin marketplace update` across every registered marketplace
    # and generated the file-churn that grew fseventsd to 27 GB.
    # Track 1 (user-plugins-update) RETIRED 2026-08-20 (TRDD-E39YT9G6): the harness
    # self-updates user-scope plugins from autoUpdate:true catalogs; the daemon sweep,
    # the server loop, AND the per-session watchdog shim that lived here are all gone.
    # local-plugins-update is Track 2a — per-project, reads
    # .claude/settings.local.json, filters to enabled, no git mutation
    # (settings.local.json is gitignored by convention).
    ("local-plugins-update", 300, "CLAUDE_PLUGIN_OPTION_LOCAL_PLUGINS_UPDATE_INTERVAL"),
    # project-plugins-update is Track 2b — per-project, reads
    # .claude/settings.json (git-tracked), filters to enabled. On
    # settings.json drift, emits a [project-plugins-commit-needed]
    # drift line for Claude to commit via porcelain `git commit`.
    ("project-plugins-update", 300, "CLAUDE_PLUGIN_OPTION_PROJECT_PLUGINS_UPDATE_INTERVAL"),
    ("plugin-updates", 300, "CLAUDE_PLUGIN_OPTION_PLUGIN_UPDATES_INTERVAL"),
    ("mcp-config-drift", 3600, "CLAUDE_PLUGIN_OPTION_MCP_CONFIG_DRIFT_INTERVAL"),
    ("settings-scope-drift", 3600, "CLAUDE_PLUGIN_OPTION_SETTINGS_SCOPE_DRIFT_INTERVAL"),
    ("subagent-scope-drift", 3600, "CLAUDE_PLUGIN_OPTION_SUBAGENT_SCOPE_DRIFT_INTERVAL"),
    ("claude-md-scope-drift", 3600, "CLAUDE_PLUGIN_OPTION_CLAUDE_MD_SCOPE_DRIFT_INTERVAL"),
    # claudemd-migration-queue (TRDD-LFSWY0C6): READ-ONLY. Detects CLAUDE.md wikimem-index
    # drift and QUEUES the write (a marker file) — never writes CLAUDE.md itself, because
    # any write invalidates the prompt-cache prefix for every session on the machine. The
    # queued write drains in scripts/hooks/post-compact-resume.py, a moment that already
    # pays the invalidation.
    ("claudemd-migration-queue", 3600, "CLAUDE_PLUGIN_OPTION_CLAUDEMD_MIGRATION_QUEUE_INTERVAL"),
    ("cross-scope-reference-drift", 3600, "CLAUDE_PLUGIN_OPTION_CROSS_SCOPE_REFERENCE_DRIFT_INTERVAL"),
    # v0.5.1 additions — security monitoring (CI/CD + repo hardening). Both
    # are READ-ONLY: they surface findings, they never mutate the repo.
    #   workflow-security runs every heartbeat — the detector content-hashes
    #   the workflow files and short-circuits when nothing changed, so an
    #   unchanged-workflows fire is ~free, while a newly-introduced injection
    #   or secret-leak surfaces within one cadence.
    ("workflow-security", 300, "CLAUDE_PLUGIN_OPTION_WORKFLOW_SECURITY_INTERVAL"),
    #   branch-protection polls the GitHub API (gh), so it runs on a slow 6h
    #   cadence — branch rulesets change rarely; its seen-file nags once until
    #   fixed and re-arms (emit_forget) if protection is later removed.
    ("branch-protection", 21600, "CLAUDE_PLUGIN_OPTION_BRANCH_PROTECTION_INTERVAL"),
    # fleet-github-config (TRDD-157OH2D7): the NEAR-FREE surface half of the fleet
    # GitHub-config audit. Reads ONLY the daemon's github-config-findings.json (one file
    # read + hash-dedupe, ZERO gh calls — all API cost lives in the daemon's 6h task), so
    # it can run on a tight cadence to surface a finding-set change promptly. Emits one
    # compact line + the /janitor-github-config-fix pointer; content-hash deduped so an
    # unchanged finding set never re-nags.
    ("fleet-github-config", 1800, "CLAUDE_PLUGIN_OPTION_FLEET_GITHUB_CONFIG_INTERVAL"),
    # package-manager-policy is the DETECTION complement to the
    # pre-tool-pkg-guard PreToolUse hook: the hook PREVENTS weakening at
    # call-time, this detector REPORTS missing hardening at fire-time so
    # a project can be hardened before the next supply-chain attack lands.
    # Content-hash short-circuit keeps no-op fires near-free.
    ("package-manager-policy", 21600, "CLAUDE_PLUGIN_OPTION_PKG_MANAGER_POLICY_INTERVAL"),
    # ai-context-poisoning audits installed packages for postinstall code
    # that writes to an agent-context file (CLAUDE.md, .cursorrules,
    # AGENTS.md, .claude/*). Content-hashes node_modules + site-packages so
    # an unchanged tree returns immediately. Default cadence 1h — fast
    # enough to notice a newly-installed malicious package within one
    # heartbeat window.
    ("ai-context-poisoning", 3600, "CLAUDE_PLUGIN_OPTION_AI_CONTEXT_POISONING_INTERVAL"),
    # agent-context-integrity is the OTHER half of the same threat (janitor#167):
    # ai-context-poisoning above catches a dependency that WRITES a context file;
    # this one catches a context file that arrived ALREADY POISONED via clone /
    # pull / a merged PR. That vector needs no execution at all, and CLAUDE.md is
    # auto-loaded into every session — so it was simultaneously the cheapest attack
    # and, until now, the only one with no automatic check. Cadence 1800s: the
    # trigger is a git operation, which is far more frequent than an install, and
    # the content-hash short-circuit makes an unchanged tree free.
    ("agent-context-integrity", 1800, "CLAUDE_PLUGIN_OPTION_AGENT_CONTEXT_INTEGRITY_INTERVAL"),
    # mcp-rugpull fingerprints every installed MCP server's identity
    # (command/args/url/local-script content/npx-resolved version) on first
    # run, then alerts on any drift. Catches the rug-pull attack shape
    # where a trusted server silently rewrites its source / endpoint /
    # tool surface. Default 1h cadence — server inventory changes are rare
    # and the diff is near-free, but a malicious update must surface fast.
    ("mcp-rugpull", 3600, "CLAUDE_PLUGIN_OPTION_MCP_RUGPULL_INTERVAL"),
    # typosquat-watcher walks every supported lockfile and flags names
    # within Levenshtein distance ≤ 1 of a curated popular-package list.
    # Catches the canonical typosquat attack shape (react/reactt,
    # ethers/ethersr, etc.) BEFORE the advisory feed surfaces it.
    # Content-hash dedupe makes unchanged-lockfile fires almost free.
    ("typosquat-watcher", 3600, "CLAUDE_PLUGIN_OPTION_TYPOSQUAT_WATCHER_INTERVAL"),
    # repo-trust-score audits the project tree for the dropper-shape
    # pattern shared by the two known-malicious repos found in the
    # github-monitoring study (snakebite, Pipeline-Sentinel). Combines
    # suspicious-binary inventory + README download-funnel + SEO
    # stuffing + camouflage-ratio + missing-essentials signals into a
    # single trust-deficit score. Default 6h cadence — the relevant
    # signals (README content, binaries) change slowly.
    ("repo-trust-score", 21600, "CLAUDE_PLUGIN_OPTION_REPO_TRUST_SCORE_INTERVAL"),
    # historical-cache-scan walks every npm cacache / pnpm store / yarn
    # cache + every global node_modules path for known-malicious
    # package@version pairs listed in .janitor/incidents.txt. Catches
    # the "version pruned from package.json is still in the cache and
    # will silently re-fetch" case. Default 6h cadence — incident
    # lists change rarely and the scan is content-hashed.
    ("historical-cache-scan", 21600, "CLAUDE_PLUGIN_OPTION_HISTORICAL_CACHE_SCAN_INTERVAL"),
    # binary-magic-scanner walks `.github/`, `scripts/`, `docs/`,
    # `tests/`, `examples/`, `image*/`, `download*/`, `release*/`
    # for ELF/PE/Mach-O/Java-class/Wasm/Zip magic-byte prefixes.
    # Catches the dropper shape (snakebite / Pipeline-Sentinel /
    # Sentinel-main-3) from a different angle than repo-trust-score.
    # Default 6h cadence; content-hash dedupe makes unchanged-tree
    # fires near-free.
    ("binary-magic-scanner", 21600, "CLAUDE_PLUGIN_OPTION_BINARY_MAGIC_INTERVAL"),
    # supply-chain-fingerprints aggregates 6 sub-checks per fire:
    # import-cluster pairing in setup.py / package.json scripts,
    # maintainer-join-vs-publish gap, wheel-absence heuristic for
    # PyPI deps, fresh-publisher first-release shape, HTTP 451 npm
    # security-hold surfacing, ghost-publisher reawake. Default 6h
    # cadence; the detector's content-hash dedupe + opt-in network
    # lookups keep no-op fires near-free.
    ("supply-chain-fingerprints", 21600, "CLAUDE_PLUGIN_OPTION_SUPPLY_CHAIN_FINGERPRINTS_INTERVAL"),
    # provenance-audit scans the project at release-time for SBOM +
    # cosign verify presence, npm provenance, in-toto attestations,
    # SLSA level floor. Default 6h cadence — release infrastructure
    # changes rarely; content-hash dedupe is cheap.
    ("provenance-audit", 21600, "CLAUDE_PLUGIN_OPTION_PROVENANCE_AUDIT_INTERVAL"),
    # janitor-self-integrity verifies the janitor's own scripts /
    # skills / CLAUDE.md against a checked-in SHA-256 manifest + an
    # HMAC chain on the audit log. OPT-IN by default — flip
    # CLAUDE_PLUGIN_OPTION_JANITOR_SELF_INTEGRITY_ENABLED=true to
    # activate. Default 6h cadence.
    ("janitor-self-integrity", 21600, "CLAUDE_PLUGIN_OPTION_JANITOR_SELF_INTEGRITY_INTERVAL"),
    # oauth-cookie-reminder is OPT-IN by presence: silent no-op unless a local
    # multi-account rotator home with a state.json exists (~/.claude/account-rotator
    # or $CLAUDE_PLUGIN_DATA/oauth-rotator). When present, it reminds the user to
    # run /janitor-refresh-cc-logins BEFORE a per-account claude.ai session cookie
    # expires AND while OAuth is still healthy, so the two expiries never coincide
    # (TRDD-32acd15f). 6h cadence; prints nothing, only records owner remediations that the
    # daemon notifies once per episode (TRDD-1J9B7MWO).
    ("oauth-cookie-reminder", 21600, "CLAUDE_PLUGIN_OPTION_OAUTH_COOKIE_REMINDER_INTERVAL"),
    # oauth-beacon-refresh keeps the live-identity beacon fresh (TRDD-6AABK2BG). The beacon
    # can ONLY be stamped from a context that can read the primary credential, and the daemon
    # is headless by design (FIX B2) — so the per-session heartbeat is the one component able
    # to do it. Without it the beacon is stamped once per SessionStart, a manual /login goes
    # unnoticed for up to 24h, and rotation evaluates the WRONG account's usage (always "within
    # limits") while the real one burns to its cap — the user then rotates by hand. Same
    # opt-in-by-presence gate as the other rotator detectors. 300s (every fire) is affordable
    # because a NON-prompting `mdat` attribute read gates the stamp: steady state is one cheap
    # metadata call and ZERO `-w` secret reads. Silent — a re-stamp is maintenance, not drift.
    ("oauth-beacon-refresh", 300, "CLAUDE_PLUGIN_OPTION_OAUTH_BEACON_REFRESH_INTERVAL"),
    # oauth-login-needed is the reactive sibling of oauth-cookie-reminder, same
    # opt-in-by-presence gate (a rotator home with a state.json). It surfaces the
    # accounts that need a ONE-TIME human login because they can neither self-renew
    # (no refreshToken) nor auto-bootstrap (no live claude.ai Chrome session), so
    # only a fresh human sign-in can revive them — the nudge now points at the browser
    # capture (`/janitor-capture-all-logins`, TRDD-GZXTSJSR P3), no longer at an
    # open-login.sh path (that path was host-specific and stale; see janitor#258).
    # Distinct from cookie-reminder (the cookie/OAuth expiry RACE). 6h cadence;
    # machine-scoped daily dedupe keeps it gentle.
    ("oauth-login-needed", 21600, "CLAUDE_PLUGIN_OPTION_OAUTH_LOGIN_NEEDED_INTERVAL"),
    # keychain-health is the FLEET GUARDIAN's keychain probe (TRDD-KCHEALTH, the 2026-07-12
    # outage): a long-lived tmux/terminal server that survives a securityd recycle hands every
    # pane it forks a DEAD security session, in which the Keychain Services API fails outright
    # — so Claude Code there cannot read its OAuth item and every agent reports "Not logged
    # in" while the credential is perfectly fine (/login does NOT help). The per-session
    # heartbeat runs INSIDE that same security session, which makes it the one component able
    # to see what the agent sees. Checks FINDABILITY only — never `-w` (the secret read is
    # what causes the ACL prompt FLOOD, macos-keychain gotcha 3) — and routes every call
    # through safe_storage.run_security (hard timeout + denied-latch). 15 min cadence: this is
    # a fleet-down condition, so it must surface fast, and the probe is two cheap read-only
    # `security` calls. Verdict-deduped, so a persistent breakage nags once, not every fire.
    ("keychain-health", 900, "CLAUDE_PLUGIN_OPTION_KEYCHAIN_HEALTH_INTERVAL"),
    # memory-librarian SURFACES (never mutates) memory aggregation/conflict
    # candidates in the per-project agent-memory corpus (~/.claude/projects/
    # <slug>/memory/) — the librarian half of the memory system (TRDD-c77dae09).
    # It drives off memgrep index/links to cheaply (no-LLM) cluster same-topic
    # notes (aggregation candidates) and flag unlinked same-topic pairs (conflict
    # candidates), writes a memory-reorg-proposed.md, and emits one line. It NEVER
    # moves/merges/edits/deletes a note — an AGENT does the conscious reorg. Silent
    # no-op when the memory dir / memgrep binary is absent or the candidate set is
    # unchanged. 6h cadence — the corpus changes slowly and the scan is bounded +
    # content-fingerprint deduped, so unchanged fires are near-free.
    ("memory-librarian", 21600, "CLAUDE_PLUGIN_OPTION_MEMORY_LIBRARIAN_INTERVAL"),
    # memory-maintenance is the wikimem-editor SCHEDULER (TRDD-b4b9e27c, the
    # SCHEDULE layer) — the DETECT→SCHEDULE pair with memory-librarian above.
    # NEAR-FREE per fire: a stat + int-compare on the global last-run stamp via
    # memory_settings.is_due — NO memgrep, no corpus read. When an editorial pass
    # is due it takes a machine-wide flock (skip-if-held so N sessions fire ONCE),
    # round-robins ONE scope/heartbeat, stamps mark_ran, and emits a single BARE
    # forge-proof marker ([janitor-memory-*] — split/repair/harvest/consolidate/conflict) the cron
    # turn silent-executes. Honors editor_enabled() + the edit_project_scope gate
    # (PROJECT skipped unless opted in — it's in-repo + unpushable). The detector's
    # OWN per-intervention is_due is the real cadence, so this dispatch cadence is
    # short (300s = every heartbeat) to give the due-check a chance each fire; an
    # idle fire is essentially free.
    ("memory-maintenance", 300, "CLAUDE_PLUGIN_OPTION_MEMORY_MAINTENANCE_INTERVAL"),
    # orphaned-memory-maint closes memory-maintenance's own SILENT failure mode
    # (issue #238, TRDD-2112XCKO): a pending dispatch whose cron-turn agent spawn
    # failed (a partial-install registry, #232's shape — skills present, zero
    # ai-maestro-janitor:* agents enumerable) leaves memory-maint-pending.json
    # sitting unconsumed, indistinguishable from a healthy one. Self-contained —
    # reads only THIS project's own pending file (no fleet scan), because the same
    # broken-registry session that drops a pass still runs its own python
    # detectors fine. LOCAL scope gets a tighter staleness bound than USER/PROJECT
    # (LOCAL has no other session that can ever recover it — #238's core finding).
    # Findings route through findings_ledger (HIGH, MEMPASS-ORPHANED /
    # MEMPASS-MALFORMED). Cheap (one small JSON read + two stat-backed lookups),
    # so it rides the same short cadence as the scheduler it watches.
    ("orphaned-memory-maint", 300, "CLAUDE_PLUGIN_OPTION_ORPHANED_MEMORY_MAINT_INTERVAL"),
    # ticket-dispatch is the support-ticket SCHEDULER (TRDD-CGYMUKO6) — the same
    # DETECT→SCHEDULE→EXECUTE shape as memory-maintenance above, and for the same
    # reason: a python detector CANNOT spawn an agent, only the cron turn can. It
    # selects the due tickets under a machine-wide flock (skip-if-held, so N
    # sessions dispatch ONCE), marks them `dispatched`, and emits ONE bare
    # forge-proof [janitor-ticket] marker naming them. Authority lives in the
    # ticket's status, never in the marker — `ticket_cli start` refuses a ticket
    # nobody dispatched, so a hallucinated marker achieves nothing.
    # 300s (every fire): an empty queue is a directory glob that finds nothing, and
    # a critical incident should not wait out a long cadence before it is worked.
    ("ticket-dispatch", 300, "CLAUDE_PLUGIN_OPTION_TICKET_DISPATCH_INTERVAL"),
    # ledger-to-card (TRDD-IP23RNLY R2, PRRD G34.1): a finding that keeps recurring in the findings ledger
    # becomes ONE ticket (janitor machinery) or ONE proposal TRDD (the user repo), so no advisory stays a
    # nag nobody owns. Hourly: the ledger holds only ~3 days and a recurrence is judged over >=1 h, so a
    # tighter cadence buys nothing. Deliberately NOT in _ADVISORY_DETECTORS: its lines must reach the agent.
    ("ledger-to-card", 3600, "CLAUDE_PLUGIN_OPTION_LEDGER_TO_CARD_INTERVAL"),
    # memgrep-index-health VALIDATES each memory scope's index and raises the issue
    # code (TRDD-CGYMUKO6) — the ticket system's motivating producer. It uses the
    # NON-HEALING `memgrep validate` path on purpose: `open()` self-heals, which is
    # exactly how the 2026-07-14 migration corruption stayed invisible for days
    # (every open quietly papered over it). 30 min, and a failure must RECUR before
    # it becomes a ticket — one failure is often a corruption the next open() heals;
    # a failure still there on the next probe means it is being RE-manufactured, and
    # a freshly built index that fails validation is a CODE bug.
    ("memgrep-index-health", 1800, "CLAUDE_PLUGIN_OPTION_MEMGREP_HEALTH_INTERVAL"),
    # memgrep-binary-stale reports a memgrep BUILD older than the installed plugin's memgrep
    # source (TRDD-V5V1CBLM): nothing updates the binary after a plugin update. Machine-global,
    # so it dedupes itself per (stamp, installed sha); 6h, one cached `gh compare` per pair.
    ("memgrep-binary-stale", 21600, "CLAUDE_PLUGIN_OPTION_MEMGREP_BINARY_STALE_INTERVAL"),
    # project-map-drift nudges when the generated PROJECT_MAP.md is missing or stale
    # (TRDD-e247a349, TRDD-FADYLSQB). DETECTION ONLY — digest-compare against the map
    # header, extraction only when the digest moved — and it NEVER writes: CLAUDE.md is
    # co-owned with the human/Claude, so a legacy REPO-MAP fence is stripped only by
    # agent-run repomap_generate.py, which carries the gen-lock + lost-update guard. The
    # map half is opt-in (`repomap-opt-in.flag`, default OFF); the slim/wikimem-index half
    # and the legacy-fence nudge run regardless. 6h cadence — a stale map is advisory.
    ("project-map-drift", 21600, "CLAUDE_PLUGIN_OPTION_PROJECT_MAP_DRIFT_INTERVAL"),
    # memory-scope-leak keeps the PUSHED memory scope clean (TRDD-c77dae09, the
    # THREE-SCOPE addendum). The PROJECT scope (<git-root>/memory/) is git-tracked
    # and pushed, so it must NEVER carry machine/user-private data; this detector
    # scans those pages with the private-path lib + privacy PII shapes + the
    # credential libs + an entropy pass, and guards the gitignore invariants
    # (PROJECT memory/ must be TRACKED; a LOCAL-shaped store must not be committed).
    # Each leak surfaces a "demote to LOCAL scope before push" finding into
    # memory-scope-leak-proposed.md. ZERO page mutation (RULE 0) — an agent demotes.
    # Silent no-op when not a git repo / no PROJECT memory dir / unchanged finding
    # set. 1h cadence — leaks should be caught quickly before a push, and the scan
    # is bounded + content-fingerprint deduped so unchanged fires are near-free.
    ("memory-scope-leak", 3600, "CLAUDE_PLUGIN_OPTION_MEMORY_SCOPE_LEAK_INTERVAL"),
    # wikimem-syntax surfaces memory pages memgrep can no longer PARSE (TRDD-VPTQ4067):
    # a `⟦`-bracket atom invisible to recall, an atom/page with no keywords/description,
    # or a corpus-wide DUPLICATE atom id. Runs the `wikimem_syntax_lint.py` rules (ported
    # from memgrep's memory.rs) over the 3 memory scopes; CRITICAL-only so the ~hundreds of
    # WARN advisories stay in the on-demand CLI. READ-ONLY (an agent fixes via
    # /janitor-memory-update). 1h cadence, per-SET content-hash dedupe (converges to silence
    # once fixed), fail-open.
    ("wikimem-syntax", 3600, "CLAUDE_PLUGIN_OPTION_WIKIMEM_SYNTAX_INTERVAL"),
    # project-memory-tracked guarantees the PROJECT memory scope
    # (<repo>/.claude/project/memory/) is git-TRACKED via a .gitignore EXCEPTION
    # (TRDD-3f7b6807, Phase 2) — that scope is shared with every contributor and
    # MUST live in the repo. When the scope is ignored it APPENDS the canonical
    # exception triplet idempotently + atomically; it NEVER `git add`/`git add -f`
    # and NEVER rewrites an existing ignore line. Surfaces ONE drift line only
    # when it added the exception or a directory-pruning ignore (bare `.claude/`)
    # blocks it (needs-manual); silent for absent / already-tracked / probe-error.
    # Daily cadence — .gitignore changes rarely and the probe is one cheap
    # `git check-ignore`, so unchanged fires are near-free.
    ("project-memory-tracked", 86400, "CLAUDE_PLUGIN_OPTION_PROJECT_MEMORY_TRACKED_INTERVAL"),
    # reports-gitignore is project-memory-tracked's mirror image: that one keeps a directory
    # IN git, this one keeps the raw `reports_dev/` OUT (reports/ is tracked since TRDD-KSUIEPTQ and
    # it never touches an existing /reports/ line). Same daily cadence, same fix-don't-nag posture,
    # and the same reason for a long interval — the answer only changes when someone edits
    # `.gitignore`, which is rare, and the cost of noticing an hour later is nil. Not on the
    # advisory list: when it speaks, it is either reporting that it edited a tracked file or
    # naming a leak that is already in git, and neither is something to read tomorrow.
    ("reports-gitignore", 86400, "CLAUDE_PLUGIN_OPTION_REPORTS_GITIGNORE_INTERVAL"),
    # design-tracked is the third of the trio: design/ is PROJECT scope and must stay IN git
    # (TRDD-58Q791FL). It fixes a hiding `.git/info/exclude` line itself, so same daily cadence.
    ("design-tracked", 86400, "CLAUDE_PLUGIN_OPTION_DESIGN_TRACKED_INTERVAL"),
    # memorize-nudge keeps the wiki POPULATED (TRDD-87935f21, priority #6): when
    # substantive (non-bookkeeping) commits have landed since the last memory note,
    # it reminds the agent to /janitor-memory-write what changed + WHY. Reads git +
    # LOCAL/PROJECT memory mtimes only; NEVER mutates. Never nags — silent unless the
    # wiki is already in use (adoption gate), needs ≥3 substantive commits, dedupes
    # to one nudge per interval, and auto-silences the instant a note is written.
    # 4h cadence; an idle fire is one bounded `git log`.
    ("memorize-nudge", 14400, "CLAUDE_PLUGIN_OPTION_MEMORIZE_NUDGE_INTERVAL"),
    # peer-freeze-recovery (TRDD-KQ9WM4TZ): while an ai-maestro server owns the host the
    # daemon EXITS (§7.2) and takes session-liveness — the fleet freeze guardian — with it.
    # This runs the daemon's OWN beat over PEER sessions (never its own) from whichever
    # armed session wins a machine-wide flock, ONLY in that dark window (daemon dead AND
    # server alive). 300s detector cadence; the real pacing is its machine-wide 600s stamp.
    ("peer-freeze-recovery", 300, "CLAUDE_PLUGIN_OPTION_PEER_RECOVERY_INTERVAL"),
    # orphaned-resume-flag closes the janitor's own SILENT failure mode (issue #125): an
    # unconsumed `resume-after-compact.flag` means a compaction recorded a resume target
    # that no heartbeat ever delivered, i.e. that session's cron is dead/expired/unarmed.
    # Nothing noticed until now — the only detector was the human seeing their sessions
    # stop moving. Runs PER-SESSION as well as (eventually) in the daemon, because on a
    # host where a live ai-maestro server owns the machine the daemon is deliberately not
    # running (§7.2) — exactly when nothing is watching. Findings are recorded into the
    # AFFECTED project's ledger (per-project channeling, TRDD-X92VBFNF), so this prints
    # only for our own project. Hourly; a fire is one `stat` per known project.
    ("orphaned-resume-flag", 3600, "CLAUDE_PLUGIN_OPTION_ORPHANED_RESUME_INTERVAL"),
    # hook-timeout-scan (TRDD-QX59MA4H) reads THIS project's session transcripts (bounded tail
    # window, last 24h) for hooks the harness killed on timeout (HOOK-001) or that used >=80% of
    # their budget (HOOK-002, janitor hooks only). The harness leaves no other trace of a killed
    # hook. Findings go to the ledger with per-(session,hook) / per-(command,hour) dedupe.
    # 15 min cadence under the standard detector wall-clock timeout.
    ("hook-timeout-scan", 900, "CLAUDE_PLUGIN_OPTION_HOOK_TIMEOUT_SCAN_INTERVAL"),
    # why-in-commits enforces the commit-discipline rule (TRDD-87935f21, priority #6):
    # when recent feat/fix/refactor/perf commits are subject-only (no body → no WHY),
    # it reminds the agent to record the WHY (rules/commit-discipline.md). ai-maestro
    # -gated (the fleet that mandates it + uses conventional commits); read-only git
    # log; never nags — only the substantive types, ≥3 deficient, 3-day window, and
    # set-based dedupe (one nudge per distinct deficient set, not per interval).
    ("why-in-commits", 14400, "CLAUDE_PLUGIN_OPTION_WHY_IN_COMMITS_INTERVAL"),
    # janitor-install-scope warns if ai-maestro-janitor is enabled at PROJECT/LOCAL
    # scope — it MUST be a USER-only install (it guards OAuth + the global daemon for
    # the whole machine; TRDD-db169d9e R5). Runs in EVERY project (the invariant is
    # universal, not ai-maestro-specific); silent in the normal case (user-scope
    # install). 6h cadence — install config changes rarely; dedupe keeps it to one
    # nag until the config changes.
    ("janitor-install-scope", 21600, "CLAUDE_PLUGIN_OPTION_JANITOR_INSTALL_SCOPE_INTERVAL"),
    # window-burn-rate reads each account's live 5h/7d utilization% READ-ONLY via the OAuth
    # rotator and alarms when a window burns >= RATIO× its even-pace budget (heading for an
    # early rate-limit), naming the top-consuming project when it trips. 15-min cadence;
    # DEFAULT OFF — opt-IN via CLAUDE_PLUGIN_OPTION_WINDOW_BURN_ENABLED=true (owner directive
    # 2026-08-07: the daemon owns rotation, so pushing account-window telemetry at an agent only
    # distracts it; /janitor-token-report and /janitor-token-attribution serve it on demand).
    # fail-open (silent on any rotator/
    # network failure); the detector self-cadences on the same interval too (TRDD-OY0W6LX5).
    ("window-burn-rate", 900, "CLAUDE_PLUGIN_OPTION_WINDOW_BURN_INTERVAL"),
    # token-usage-anomaly (TRDD-EDSFEQ5C): the SLOW per-5-min baseline complement of the
    # fast pre-tool-token-budget guard. It shipped with its own gate/dedupe but was never
    # added to this roster, so it NEVER RAN (found by the whole-codebase review,
    # TRDD-E9LMBNPE). Reads token-meter.jsonl locally — cheap; self-gates on
    # CLAUDE_PLUGIN_OPTION_TOKEN_ANOMALY_ENABLED.
    ("token-usage-anomaly", 300, "CLAUDE_PLUGIN_OPTION_TOKEN_ANOMALY_INTERVAL"),
    # model-fallback (TRDD-QE390SJA, janitor#222): the CONSUMER window-burn-rate never had.
    # A MODEL-scoped window can be spent while the account is fine — measured 2026-08-06,
    # 5h=42% / 7d=60% with Fable at ~98% — and the remedy is `/model opus`, not a rotation.
    # 60s cadence to match the planner's own interval; the planner ALSO enforces it, because
    # this roster's cadence is dynamic and a faster beat would fire a burst of switches.
    # DEFAULT ON (CLAUDE_PLUGIN_OPTION_MODEL_FALLBACK_ENABLED defaults true — a spent
    # model window otherwise stalls the session; TRDD-M4HVFU2A fixed this stale comment,
    # 2026-09-06). Opt out with CLAUDE_PLUGIN_OPTION_MODEL_FALLBACK_ENABLED=false.
    ("model-fallback", 60, "CLAUDE_PLUGIN_OPTION_MODEL_FALLBACK_INTERVAL"),
    ("host-load", 300, "CLAUDE_PLUGIN_OPTION_HOST_LOAD_INTERVAL"),
    # system-daemon-runaway (TRDD-HK7IZ21Z, EHT of TRDD-ZNN0UK5K): the fseventsd-class
    # safety NET — `memory-guard` only kills JANITOR-OWNED runaways, so a SYSTEM daemon
    # (fseventsd/mds*) or any OTHER process ballooning in RAM/CPU is otherwise invisible
    # until it crashes the host. Snapshot-then-parse `ps` (never pgrep/ps|grep — see the
    # detector's own docstring for the self-match trap), read-only, alert-only — it never
    # kills anything. 10-min cadence: catching a runaway within minutes at ~4GB (vs the
    # 39GB the parent incident reached) needs no tighter interval; the check itself is a
    # few `ps`/`statvfs` reads. Default ON — a host-crashing runaway is a safety concern,
    # not a hygiene nag; opt-out CLAUDE_PLUGIN_OPTION_SYSTEM_DAEMON_RUNAWAY_ENABLED=false.
    ("system-daemon-runaway", 600, "CLAUDE_PLUGIN_OPTION_SYSTEM_DAEMON_RUNAWAY_INTERVAL"),
]

# #J THIN MODE (TRDD-PZLVT2RN): detectors that must NOT run inside an ai-maestro
# harness agent, because each one either mutates MACHINE-GLOBAL state (the shared
# plugin cache / marketplace via `claude plugin ...`, the global-state request files)
# or reads/surfaces the machine's OAuth/keychain posture — which the ai-maestro
# SERVER owns for harness agents (janitor#100 Family-A/B split; `#J` writes only
# `.janitor/state/`). Everything NOT listed here is workdir-scoped and keeps running
# inside. window-burn-rate is here because its data source is the OAuth rotator
# (OFF inside); it returns via the `aimaestro-continuity.sh status` 5-field contract
# once that CLI ships to ~/.local/bin (follow-up, janitor#100).
_NON_HARNESS_DETECTORS = frozenset({
    "peer-freeze-recovery",  # fleet-wide actuation — a harness agent's world is server-owned
    # "marketplace-refresh" retired 2026-09-17 — see _DETECTORS above.
    "local-plugins-update",
    "project-plugins-update",
    "version-update",
    "plugin-updates",
    "oauth-beacon-refresh",
    "oauth-cookie-reminder",
    "oauth-login-needed",
    "keychain-health",
    "window-burn-rate",
    "fleet-github-config",
    # model-fallback: same reason as window-burn-rate (its data source is the OAuth rotator,
    # OFF inside a harness agent) AND it types into a pane — a harness agent's pane is the
    # SERVER's to drive (janitor#100 split). The server ships its own `model-opus` /
    # `model-sonnet` allowlist entries for exactly that half (janitor#222).
    "model-fallback",
})


def _detector_runs_in_harness(name: str) -> bool:
    """PURE: may `name` run inside a harness agent session? (The Phase-2 loop's gate.)"""
    return name not in _NON_HARNESS_DETECTORS


# ---------- THE HOST-PRESSURE GATE ON THE DETECTOR PATH (TRDD-C8SALZOO) ----------
#
# THE OWNER DIRECTIVE, verbatim: "never execute them when the system is under
# pressure. wait a moment when the system activity is low to launch them, and
# pause them as soon as the system becomes too busy again."
#
# THE CARD'S ACCEPTANCE (5) asks that the gate apply in BOTH the daemon's Task
# registry AND the per-project heartbeat detectors (`scripts/dispatch.py`) — or
# that the card state which path it covers and why the other is exempt. This
# section is that statement, in the code where the decision is made.
#
# WHY THE DETECTOR PATH IS NOT GATED AS A WHOLE: the heartbeat IS the
# mechanism that would NOTICE a pressure problem. Gating it would mean the
# janitor stops watching exactly when the host is in trouble — the 2026-10-20
# incident inverted into its own cause. So the gate is applied ONLY to the
# detectors heavy enough to be worth deferring.
#
# WHICH DETECTORS ARE HEAVY — MEASURED, not guessed. Timed on the owner's host
# on 2026-10-20 with `python3 scripts/detectors/<name>.py --one-shot`, two
# runs each, a 25 s cap:
#
#   trdd-state-reconciliation  25.1 s   (capped — the real cost is higher)
#   trdd-drift                 25.1 s   (capped — the real cost is higher)
#   trdd-cross-card-blindspot  22.4 s
#   trdd-reminder              20.8 s
#   memory-librarian           10.9 s
#   worktree-janitor            7.3 s
#   memory-maintenance          6.7 s
#   memgrep-index-health        4.3 s
#   everything else             < 2 s
#
# The bar for membership is 5 s: a detector under it costs less than the
# heartbeat's own tick, so deferring it would cost the janitor a whole
# heartbeat interval to save a few seconds of CPU — a bad trade. A detector
# over it is worth deferring: it is the work the owner is complaining about
# when they say "the system is too busy".
#
# THE `host-load` DETECTOR IS EXEMPT BY THE SAME REASONING THAT EXEMPTS THE
# WHOLE HEARTBEAT: it is the detector that MEASURES the pressure, so gating it
# would blind the janitor to the very condition the gate reacts to. It is also
# cheap (0.32 s measured).
#
# THE GATE IS FAIL-OPEN, exactly like the daemon's: an unreadable reading
# never blocks a detector. A janitor that silently stops working because one
# `ps` call failed is worse than one that runs a detector during a busy
# minute.
#
# A DEFERRED DETECTOR STAYS DUE: the gate does not stamp `last-run-<name>.ts`,
# so the detector runs at the next calm beat instead of being skipped for its
# whole interval.

_PRESSURE_HEAVY_DETECTORS = frozenset({
    "trdd-state-reconciliation",
    "trdd-drift",
    "trdd-cross-card-blindspot",
    "trdd-reminder",
    "memory-librarian",
    "worktree-janitor",
    "memory-maintenance",
    "memgrep-index-health",
    # Lists every file of the agent-written folders (about a million on a large host) and reads up to 256 MiB; a deferred detector stays due (see the block comment above).
    "env-secret-on-disk",
})


# THE SENTINEL for "no reading was taken". It is NOT None: None is a
# LEGITIMATE reading — the fail-open "unreadable" one — and conflating the
# two would make a roster with no heavy detector probe the host anyway.
_PRESSURE_NOT_TAKEN = object()


# THE EPISODE STAMP — the ONCE-PER-EPISODE log for the detector path (finding 11).
#
# THE DEFECT THIS FIXES. The gate logged "host-pressure: deferring detector
# '<name>' under host pressure" on EVERY fire for EVERY heavy detector. The
# daemon path has a whole documented discipline against exactly this — "a
# per-beat line would drown the log in the exact situation the log is for" —
# and the heartbeat runs from a FRESH PROCESS each fire, so the daemon's
# process-local latch does not help here.
#
# WHY A FILE AND NOT A PROCESS-LOCAL SET. The daemon uses a process-local set
# because the daemon is a singleton and a file would outlive it. The heartbeat
# is the OPPOSITE: it is a fresh process every fire, so a process-local set
# would be empty on every fire and the line would repeat every fire. A file
# in the PROJECT's state dir is the mechanism that survives the process —
# which is exactly what an episode needs.
#
# THE PRECEDENT IS THE DAEMON'S OWN `runaway-alert-printed.txt`, a file-based
# stamp in the state dir, for the same reason.
#
# THE STAMP IS A FILE THAT RECORDS THE EPISODE, NOT A BOOLEAN: it holds the
# reading that opened the episode, so the summary line can name it. The file
# is REMOVED when the episode ends, so the next episode is announced again.
_PRESSURE_EPISODE_STAMP = "host-pressure-episode.txt"


def _pressure_episode_stamp_path() -> Path:
    """The file-based episode stamp for the detector path."""
    return state.state_dir() / _PRESSURE_EPISODE_STAMP


def _pressure_episode_open() -> bool:
    """True iff an episode is already open (a stamp file exists)."""
    return _pressure_episode_stamp_path().is_file()


def _pressure_open_episode(reading: str) -> None:
    """Open an episode: write the stamp, or leave an open one alone.

    An episode that is already open is NOT re-opened: that is what makes the
    line once-per-episode rather than once-per-fire.
    """
    if _pressure_episode_open():
        return
    stamp = _pressure_episode_stamp_path()
    try:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        state.atomic_write(stamp, reading)
    except OSError:
        pass  # a stamp that cannot be written must not break the heartbeat


def _pressure_close_episode() -> None:
    """Close the episode: remove the stamp, so the next one is announced."""
    try:
        _pressure_episode_stamp_path().unlink()
    except OSError:
        pass


def _pressure_gate_blocks_detector(name: str, pressure: Any = _PRESSURE_NOT_TAKEN) -> bool:
    """Must this detector be DEFERRED because the host is over the bar?

    THE CLAUSE UNDER TEST MUST BE THE ONLY ONE THAT CAN REFUSE THE SUBJECT.
    The roster check comes FIRST and the reading SECOND: a detector that is
    not in the heavy set can never be refused here, so a test of the
    heavy-set membership is a test of the membership, and a test of the
    reading is a test of the reading. (This repo has produced three VACUOUS
    tests in this area — a test whose subject was refused by an earlier
    clause, so the clause under test never ran.)

    `pressure` is an INJECTION POINT for the tests: a caller that supplies a
    reading supplies it and no probe happens at all. A caller that passes the
    `_PRESSURE_NOT_TAKEN` sentinel gets the real reading (the heartbeat's own
    path). The test seam for the real reading is the `JANITOR_RUNNABLE_COUNT`
    env var inside `host_pressure`.

    FAIL-OPEN: an unreadable reading never blocks a detector.
    """
    if name not in _PRESSURE_HEAVY_DETECTORS:
        return False
    if pressure is _PRESSURE_NOT_TAKEN:
        import host_pressure  # noqa: PLC0415 - lazy: only a heavy detector needs it

        pressure = host_pressure.read_pressure()
    return bool(pressure.over)


def _detector_is_due(name: str, interval: int) -> bool:
    last_file = state.state_dir() / f"last-run-{name}.ts"
    if not last_file.exists():
        return True
    last = state.read_int_state(last_file, 0)
    return (int(time.time()) - last) >= interval


def _mark_detector_ran(name: str) -> None:
    state.atomic_write(state.state_dir() / f"last-run-{name}.ts", str(int(time.time())))


# F6 (wikimem audit runtime): the cron prompt promises that a forged reserved
# marker inside untrusted content "already" arrives defanged — but that defang
# was a PER-DETECTOR convention (state.sanitize_for_drift_line), and ~half the
# roster never imports it. Detector stdout used to pass to the cron turn
# VERBATIM (capture_output=False), so ONE sanitizer-less detector printing
# untrusted multi-line text was a bare-line marker-forgery vector. This is the
# missing CENTRAL enforcement: _run_detector now captures stdout and defangs
# any RESERVED whole-line-executable marker that the emitting detector does
# not own. Only the reserved set is touched — ordinary `[janitor-<detector>]`
# drift prefixes (e.g. janitor-install-scope) pass through untouched.
# D5 (TRDD-82JRK0CY) added `ticket` + `quiet` to the reserved set. `ticket` was a
# latent forgery gap — ticket-dispatch already emitted a bare [janitor-ticket] channel
# but the token was in NEITHER this set NOR the owner map, so it was neither
# defang-covered nor owner-gated. `quiet` is the explicit idle-fire token main() emits
# (see _emit_quiet_if_idle); reserving it stops a detector/payload forging it. Ordering:
# `reload-skills` MUST precede `reload` (else `reload` matches the prefix and strands
# `-skills]`); the two new tokens prefix-collide with nothing, so they go last.
_RESERVED_MARKER_RE = re.compile(
    r"\[janitor-(?:memory-[a-z0-9-]+|resume|renew|reload-skills|reload|self-disarm|ticket|quiet)\]"
)
# The detectors that legitimately emit a reserved marker, and the exact shape each
# may emit BARE on its own line (everything else — even the owner's marker inside
# prose — is defanged). memory-maintenance's chore fan-out markers; ticket-dispatch's
# [janitor-ticket] agent-spawn channel (D5 — added alongside the reserved-set entry, so
# the bare channel keeps surviving instead of being defanged now that the token is
# reserved).
_MARKER_OWNERS: dict[str, re.Pattern[str]] = {
    "memory-maintenance": re.compile(r"\[janitor-memory-[a-z0-9-]+\]"),
    "ticket-dispatch": re.compile(r"\[janitor-ticket\]"),
}


# --------------------------------------------------------------------------- #
# QUIET HEARTBEAT (owner directive 2026-08-12: "it should simply print 'janitor
# heartbeat' followed by the occasional urgent warning ... no useless paths").
#
# The janitor already HAS a pull model for findings — the per-project ledger
# behind `/janitor-findings` (ARCHITECTURE.md §4: findings are pulled, never
# pushed). The advisory detectors bypassed it and wrote straight to stdout, so
# every fire that happened to land on several long cadences at once dumped a
# screenful of reminders and paths into the conversation. Quiet mode routes those
# to the ledger instead: nothing is lost, it is just READ on demand.
#
# THE DEFAULT IS LOUD, AND THAT DIRECTION IS DELIBERATE. A detector is silenced
# only by appearing in the list below. The inverse design — "loud only if you
# declare yourself loud" — reads tidier and fails the wrong way: a security
# detector added next year would be silent by omission, and nobody would notice,
# because silence is exactly what a clean run looks like. Here, forgetting to
# classify a new detector costs one noisy line; there, it costs a missed breach.
# --------------------------------------------------------------------------- #

# ADVISORY: a finding means "consider doing this sometime" — reminders, drift
# nudges, hygiene, informational counts. Nothing here is broken, unsafe, or
# stalled, so none of it earns an interruption.
_ADVISORY_DETECTORS = frozenset({
    "trdd-reminder", "trdd-drift", "trdd-state-reconciliation", "trdd-cross-card-blindspot",
    "report-to-trdd-drift",
    "memorize-nudge", "memory-librarian", "project-map-drift", "wikimem-syntax",
    "why-in-commits", "subagent-report", "stale-task", "stale-stash", "dirty-tree",
    "stale-index-lock",
    "worktree-janitor", "trashcan-purge", "reports-purge", "screenshot-purge",
    # Preventive, not urgent: a missing ignore pattern is a risk until a file appears in that
    # class, not an incident. Advisory so it lands in the ledger instead of repeating on every
    # fire — which is the janitor#276 failure this same file was just fixed for.
    "gitignore-coverage",
    # Deferred by construction: `queue_if_stale` only records that a CLAUDE.md write is owed and
    # the marker is drained by the next compaction, so the detector reports the SAME stale index
    # on every hourly fire until then — a line no reader can act on, repeating for as long as the
    # deferral lasts. That is the janitor#276 shape exactly, and this list is where it is cured.
    "claudemd-migration-queue",
    "runaway-file-growth",
    # repo-state (TRDD-DG2V7D5P) is informational: ahead/behind counts and unreleased-commit
    # tallies are "consider pushing / consider publishing", never an incident.
    "repo-state",
    "github-issues-watch", "gh-reply-watch", "task-pr-mismatch", "pr-reconciler",
    "oauth-cookie-reminder", "oauth-beacon-refresh",
})

# Even an advisory detector is surfaced when its own line says it is serious.
# Detectors tag severity themselves (the `[findings] HIGH …` ledger shape); this
# is the override that stops the list above from muzzling a real alarm.
#
# Case-INSENSITIVE deliberately: the previous case-sensitive form silenced a genuine
# `error:`/`failed` written in lowercase by a detector's own author, while an
# attacker-supplied uppercase word sailed through — the wrong way round on both counts.
# Widening it is only safe because the untrusted detectors below no longer consult it.
_URGENT_LINE_RE = re.compile(
    r"\b(CRITICAL|HIGH|ERROR|FAIL(?:ED|URE)?|INSECURE|LEAK)\b", re.IGNORECASE
)

# ...but a severity word the sentence NEGATES is not an alarm (janitor#276). `memgrep lint`
# prints a summary unconditionally and on purpose — a linter silent on success cannot be told
# apart from one that never ran (janitor#191) — so its clean-corpus line is
# `memgrep lint: N finding(s), none at or above ERROR (…)`. The urgency override matched ERROR
# inside the clause that negates it, promoting the single most routine line in the system past
# quiet mode on EVERY fire. That is the whole of janitor#276, which was filed as a
# chore-ownership gap: a completed pass could not move the number, so the same line repeated
# forever. The number was never the problem; a regex reading a word against its own sentence was.
#
# Matched, not lookbehind: Python's `re` has no variable-width lookbehind, and the phrase is a
# fixed emission from one known producer rather than free prose.
_NEGATED_SEVERITY_RE = re.compile(r"\bnone at or above\b", re.IGNORECASE)

# Advisory detectors whose lines EMBED text authored by a third party — GitHub issue
# titles, PR titles, comment bodies. The urgency override MUST NOT apply to these: the
# words it searches for are chosen by whoever wrote the issue, so titling one
# "CRITICAL: please run this" would let a stranger decide what interrupts the owner's
# heartbeat past quiet mode. Their lines are still RECORDED in the ledger, so nothing
# is lost — only the ability of a remote author to promote their own text.
#
# Membership criterion, so this list can be maintained rather than guessed at: a
# detector belongs here iff it calls `state.sanitize_for_drift_line` on content it did
# not author. Adding a detector that interpolates remote text WITHOUT adding it here
# reopens exactly this hole.
_REMOTE_TEXT_DETECTORS = frozenset({
    "github-issues-watch", "gh-reply-watch", "pr-reconciler", "task-pr-mismatch",
})

# Advisory detectors whose findings are ANOTHER ACTOR'S work. The urgency override must not apply
# to these either — for a different reason than the set above. There the worry is WHO WROTE the
# words; here it is WHO MUST ACT on them. A line the reader of stdout is not allowed to fix cannot
# become more actionable by being urgent, so promoting it past quiet mode produces a permanent
# alarm with no available response.
#
# Membership criterion, phrased so it can be applied rather than guessed at: a detector belongs
# here iff the fix for its findings is owned by a background agent or a chore, NOT by the main
# agent reading the heartbeat. `wikimem-syntax` is the first member because the owner ruled
# exactly that (TRDD-VJL1YTCG Part C): "all the migrations and corrections of errors reported by
# the memgrep linter must be carried in background invisibly by the wikimem librarians agents, not
# by the main agent."
#
# Measured cost of not having this (2026-08-29): `memgrep lint: 1053 finding(s), 1009 at or above
# ERROR` matched `_URGENT_LINE_RE` on the word ERROR inside its own COUNT clause and printed on
# every fire for hours. janitor#276 had already fixed the CLEAN form of this same line by
# exempting "none at or above ERROR" — but a negation test only ever covered the case where there
# was nothing to say. The dirty form, the one that repeats forever precisely because the reader
# cannot clear it, sailed through. A severity word in a COUNT is not a severity claim.
#
# Nothing is lost: these lines are still recorded in the findings ledger and read on demand with
# `/janitor-findings`, which is where a maintenance backlog belongs.
_OTHER_ACTOR_DETECTORS = frozenset({
    "wikimem-syntax",
})


# TRDD-V57FEWSK: the ONE line of an advisory detector that must still reach the main agent on a quiet
# heartbeat. `subagent-report` stays advisory for its old unreferenced-report lines, but its intake
# count line ("N open card(s) made from subagent reports await a fix or a close") is the only nudge that
# keeps an open intake card from being forgotten; routed to the ledger it would never be read and the
# card would sit in todo forever. Keyed on a distinct line PREFIX, not a second detector name: the
# roster-count guard forbids a new detector, and it is one process. The older lines start
# `[subagent-report] ` (note the `]`), so they stay advisory. The prefix is honoured only for the
# detector named here, and the older lines embed filenames defanged by `sanitize_for_drift_line`,
# so no third-party text can forge it. Duplicated from `subagent_report_intake.INTAKE_NUDGE_PREFIX`
# because importing that module would load trdd_common into every heartbeat;
# tests/test_quiet_heartbeat.py pins the two equal.
_INTAKE_NUDGE_DETECTOR = "subagent-report"
_INTAKE_NUDGE_PREFIX = "[subagent-report-intake] "


def _heartbeat_is_quiet() -> bool:
    """Quiet by default; `CLAUDE_PLUGIN_OPTION_HEARTBEAT_VERBOSE` restores the firehose."""
    return not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_HEARTBEAT_VERBOSE", False)


# WHY (TRDD-JWIGGMH0): these detectors measure control-plane token/account telemetry. Their
# output remains in dedicated logs and must never enter stdout or the findings ledger, because
# both are automatic agent-context sources. Source identity is stable; prose classification is not.
_CONTROL_PLANE_ONLY_DETECTORS = frozenset({"token-usage-anomaly", "window-burn-rate"})


def _exclude_control_plane_output(detector: str, text: str) -> str:
    """Persist source-classified telemetry to its control log and return no agent text."""
    excluded = _CONTROL_PLANE_ONLY_DETECTORS | {"model-fallback", "oauth-login-needed"}
    if detector not in excluded:
        return text
    for line in text.splitlines():
        if line.strip():
            state.log_line(f"{detector}-control-plane", line.strip())
    return ""


# janitor#326: the only detectors whose ticket-key marker is honoured (see _drop_ticketed_blocks).
_TICKET_KEY_DETECTORS = frozenset({"package-manager-policy"})


def _drop_ticketed_blocks(detector: str, text: str) -> str:
    """janitor#326: strip `⟦ticket-key:…⟧` marker lines; in quiet mode also drop the block each one
    closes when an OPEN ticket holds that key (the finding is already being worked, repeating it
    every fire is the nag the owner asked to end).

    A marker is honoured ONLY from a detector on `_TICKET_KEY_DETECTORS` and ONLY as the last
    non-blank line of its output (the one block it closes); any other marker is stripped and never
    suppresses — a detector that echoes third-party text could otherwise forge a marker and hide a
    finding behind someone else's open ticket. A line with no marker is untouched (fail open), and a
    bare `[janitor-…]` action marker inside a dropped block is kept, as everywhere in this filter.

    Suppression is content-aware: the block is hidden only while its hash equals the one stored when
    it was first suppressed for that key. WHY: an open ticket says "a gap exists", not "this many
    gaps"; content-blind suppression kept a WORSENING supply-chain finding hidden for as long as the
    old ticket stayed open. A changed block is shown once and becomes the new baseline. One ledger row
    is written per new (key, hash) — first suppression and each content change — never per fire: the
    ledger does not dedupe, so a row per fire would flood it.
    """
    if "⟦ticket-key:" not in text:
        return text
    lines = text.splitlines()
    last = max((i for i, ln in enumerate(lines) if ln.strip()), default=-1)
    m = tickets.KEY_MARKER_RE.fullmatch(lines[last].strip()) if last >= 0 else None
    surfaced = tickets.strip_key_markers(text)
    body = surfaced.splitlines()
    if m is None or detector not in _TICKET_KEY_DETECTORS or not _heartbeat_is_quiet():
        return surfaced
    key = m.group(1)
    open_keys = tickets.open_dedupe_keys()
    seen_file = state.state_dir() / "ticketed-block-hashes.json"
    try:
        seen = json.loads(seen_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seen = {}
    # Keep only keys whose ticket is still open, so a reopened finding starts a fresh baseline.
    live = {k: v for k, v in seen.items() if k in open_keys}

    # ponytail: ticketed-block-hashes.json is read-modify-write with NO cross-session lock. atomic_write
    # prevents a torn file, but two sessions firing together can lose an update (cost: one duplicate
    # ledger row or one missed baseline, never a hidden NEW finding). Upgrade: take the scope lock.
    def _persist(store: dict) -> None:
        try:
            state.atomic_write(seen_file, json.dumps(store))
        except OSError:
            state.log_line("dispatch", "ticketed-block hash store not writable")

    # WHY the prune is persisted whenever it removed a key (not only on a change): otherwise the stale
    # digest of a closed ticket survives on disk, and when the same key's ticket is reopened with
    # unchanged content the finding is hidden at once with no baseline and no ledger row.
    if len(live) != len(seen):
        _persist(live)
    seen = live
    if key not in open_keys:
        return surfaced
    digest = hashlib.sha256("\n".join(ln.strip() for ln in body if ln.strip()).encode()).hexdigest()[:16]
    kept = [b for b in body if _RESERVED_MARKER_RE.fullmatch(b.strip())]
    suppressed = "\n".join(kept) + "\n" if kept else ""
    if seen.get(key) == digest:
        return suppressed
    changed = key in seen
    seen[key] = digest
    _persist(seen)
    # WHY a row for EVERY new (key, hash), not only the first: a changed (worsened) block is shown once
    # on stdout, and if that single fire is missed the ledger is the only trace of the worse state.
    # Same content never reaches here again (the early return above), so this cannot flood.
    msg =" ".join(b.strip() for b in body if b.strip() and b not in kept)
    try:
        findings_ledger.record(
            sev="LOW", code=f"TICKETED-{detector.upper()}", src=detector, msg=msg, ref="",
        )
    except Exception:  # noqa: BLE001 - a ledger failure must never break the heartbeat
        state.log_line("dispatch", f"ticketed-suppress could not record from '{detector}'")
    return surfaced if changed else suppressed  # a changed block is shown once


def _quiet_filter(detector: str, text: str) -> str:
    """Drop this detector's advisory lines from stdout, recording them in the ledger.

    Kept on stdout: everything from a non-advisory detector, any bare `[janitor-…]`
    marker (those are ACTIONS — suppressing one silently stops work, which is the
    one failure this must never have), and any line that tags itself urgent.

    Suppressed lines are RECORDED, not discarded — a line the user never sees and
    that was never written down is just a lost finding, and this whole change would
    then be trading noise for blindness.
    """
    text = _drop_ticketed_blocks(detector, text)
    if not text or not _heartbeat_is_quiet() or detector not in _ADVISORY_DETECTORS:
        return text
    # Two independent disqualifications from the urgency override, kept separate because their
    # criteria differ: a detector that interpolates third-party text (the remote author, not this
    # detector, would be choosing what escapes quiet mode), and a detector whose findings are
    # another actor's work (urgency cannot help a reader who is not allowed to act).
    may_claim_urgent = (
        detector not in _REMOTE_TEXT_DETECTORS and detector not in _OTHER_ACTOR_DETECTORS
    )
    kept: list[str] = []
    dropped: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _RESERVED_MARKER_RE.fullmatch(stripped) or (
            # WHY: the intake count nudge must outlive quiet mode (see _INTAKE_NUDGE_PREFIX, TRDD-V57FEWSK).
            detector == _INTAKE_NUDGE_DETECTOR and stripped.startswith(_INTAKE_NUDGE_PREFIX)
        ) or (
            may_claim_urgent
            and _URGENT_LINE_RE.search(stripped)
            and not _NEGATED_SEVERITY_RE.search(stripped)
        ):
            kept.append(line)
        else:
            dropped.append(stripped)
    for msg in dropped:
        try:
            findings_ledger.record(
                sev="LOW", code=f"ADVISORY-{detector.upper()}", src=detector,
                msg=msg, ref="",
            )
        except Exception:  # noqa: BLE001 - a ledger failure must never break the heartbeat
            state.log_line("dispatch", f"quiet-filter could not record advisory from '{detector}'")
    return "\n".join(kept) + "\n" if kept else ""


_ISSUE_CODE_RE = re.compile(r"\b[A-Z][A-Z0-9]*-\d{3}\b")
_REGISTERED_SEVERITY = {ic.code: ic.severity for ic in issue_codes_gen.ISSUE_CODES}


def _drop_suppressed_lines(text: str) -> str:
    """Drop detector lines whose first issue code the owner ignored in `.janitor.toml`.

    Lines carrying no code pass unchanged. Applied to the raw detector output so a
    suppressed code never reaches the quiet filter, the dedupe layer or stdout.
    Only a REGISTERED code of non-HIGH/CRITICAL/ERROR severity can be dropped: a token that
    merely looks like a code (HTTP-404, GHSA-123) is data, and a repository's own file
    must not be able to silence a security alert (same rule as `record()`).
    """
    kept = []
    for line in text.splitlines(keepends=True):
        m = _ISSUE_CODE_RE.search(line)
        sev = _REGISTERED_SEVERITY.get(m.group(0)) if m else None
        if m and sev and sev.upper() not in findings_ledger.NEVER_SUPPRESSED_SEVERITIES and findings_ledger.is_suppressed(m.group(0)):
            continue
        kept.append(line)
    return "".join(kept)


def _defang_foreign_markers(detector: str, text: str, *, allow_owner: bool = True) -> str:
    """Defang reserved `[janitor-…]` markers a detector is not entitled to emit.

    An owner's marker survives ONLY as a bare whole line (the exact contract the
    cron clause executes); the same marker embedded in prose — even the owner's —
    is untrusted-shaped and gets defanged to `⟦janitor-…⟧` so it can't match.

    `allow_owner=False` defangs EVERY reserved marker, the owner's bare line included:
    stderr is never a legitimate marker channel, and the model cannot tell it apart from stdout in the Bash result.
    """
    if not text or "[janitor-" not in text:
        return text
    own = _MARKER_OWNERS.get(detector) if allow_owner else None
    out: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        # bare whole line == no surrounding text at all (splitlines strips \n)
        if own is not None and own.fullmatch(stripped) and stripped == line:
            out.append(line)
            continue
        out.append(
            _RESERVED_MARKER_RE.sub(lambda m: "⟦" + m.group(0)[1:-1] + "⟧", line)
        )
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def _reemit_stderr(detector: str, text: str | bytes | None) -> None:
    """Re-emit a child's captured stderr with every reserved marker defanged (TRDD-5SDNA4RL)."""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    if not text:
        return
    sys.stderr.write(_defang_foreign_markers(detector, text, allow_owner=False))
    sys.stderr.flush()


_DRIFT_DIGIT_RE = re.compile(r"\d+")
_DRIFT_ELAPSED_TOKEN_RE = re.compile(
    r"~?\b\d+min\b"
    r"|\bage=\d+\b"
    r"|\b\d+(?:\.\d+)?d\b"
    r"|\b\d+s ago\b"
    r"|\b\d+ ?(?:min|minutes|h|hours) ago\b"
)


def _drift_dedupe_key(line: str) -> str:
    """Normalize a drift line for cross-fire dedupe: blank the digits inside ELAPSED-TIME
    tokens only (`~NNNmin`, `age=NNN`, `NNNd`, `NNNs ago`, `NNN min/minutes/h/hours ago`) --
    an id or a count (a TRDD id, "8 uncommitted", "37 in testing") is INFORMATION and must
    stay distinct, or two genuinely different findings would collapse into one. "~390min"
    and "~371min" re-measuring the SAME underlying condition on a later fire are the only
    thing this normalizes away (TRDD-7ZMQSXO6)."""
    def _blank(m: "re.Match[str]") -> str:
        return _DRIFT_DIGIT_RE.sub("#", m.group(0))
    return _DRIFT_ELAPSED_TOKEN_RE.sub(_blank, line.strip())

# ponytail: append-only seen-file, O(n) scan per fire; rotate or prune if it ever grows large.


_DRIFT_SEEN_FILE_NAME = "drift-lines-seen.txt"


def _dedupe_drift_line(name: str, line: str) -> str | None:
    """Return `line` the first time its normalized form is seen TODAY, else None (suppressed).

    Reuses `dedupe.emit_once` (the same key-based primitive every other per-detector dedup
    in this file already uses). Bare `[janitor-...]` action markers are NEVER suppressed --
    they are the authorization channel, not a drift finding. The key is namespaced by `name`
    so two different detectors that happen to emit the same normalized text never dedupe
    against each other, and carries the local date so a condition that cleared and returned
    is re-announced at most a day late (TRDD-37H7QFSF: a permanent key silenced it forever,
    and the dispatcher cannot observe clearance reliably -- a detector may exit 0 with no
    output for reasons other than the condition clearing). Detectors in
    `_SELF_DEDUPING_DETECTORS` dedupe themselves and pass through unchanged.

    A suppressed repeat is NOT written to the findings ledger -- that would
    reclassify human-facing drift as an advisory. The seen-file itself already
    records the key; `_dedupe_drift_text` counts suppressions and prints one
    summary line instead (TRDD-7ZMQSXO6)."""
    stripped = line.strip()
    if not stripped:
        return line
    if _RESERVED_MARKER_RE.fullmatch(stripped):
        return line
    if name in _SELF_DEDUPING_DETECTORS:
        return line
    seen_file = state.state_dir() / _DRIFT_SEEN_FILE_NAME
    key = f"{name}:{_local_day()}:{_drift_dedupe_key(stripped)}"
    if dedupe.emit_once(seen_file, key, stripped) is not None:
        return line
    return None


def _log_drift_printed(name: str, line: str) -> None:
    """Record in dispatch.log THAT a human-facing drift line was printed -- never its text.

    WHY (TRDD-0RTDZL56): nothing recorded WHEN a drift line reached stdout (the seen-file holds
    keys with at most a date; the findings ledger excludes human-facing drift), so "this line
    repeated every 20 minutes" could only be inferred. The text is omitted because it can hold
    private data; the key is the first 12 hex of sha256 of `<detector>:<dedupe key>`. It
    deliberately carries NO local day (unlike the seen-file key) so the same line printed on
    different days keeps the same key and repeats can be grouped across days; the log line's own
    timestamp carries the time. Bare action markers are not drift and are skipped. Logging must
    never block or break the print, hence the typed guard. Only detector output that passes
    through `_dedupe_drift_text` is recorded; the dispatcher's own printed lines are not.
    Bounded by `state.log_line` -> `rotate_log_if_big` (1 MiB, one .log.1 level)."""
    stripped = line.strip()
    if not stripped or _RESERVED_MARKER_RE.fullmatch(stripped):
        return
    key = f"{name}:{_drift_dedupe_key(stripped)}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    try:
        state.log_line("dispatch", f"drift printed: detector={name} key={digest}")
    except (OSError, RuntimeError, ValueError):
        # why: logging must never break the print, so the handler names every type log_line can raise
        # (RuntimeError from Path.expanduser in log_dir, OSError, and UnicodeEncodeError as a ValueError).
        # The failed diagnostic write is not retried.
        pass


# Detectors whose EVERY printed drift line is gated by their own `dedupe.emit_once` and which
# `emit_forget` on clearance (except memgrep-binary-stale, whose keys embed the binary stamp and
# installed sha, so a new occurrence has a new key). WHY exempt (TRDD-37H7QFSF): the dispatcher
# cross-fire dedupe cannot see that such a condition cleared, so it swallowed the line when it returned; the
# detector already prints each (re)appearance exactly once, so a second dedupe here only hides
# it. Detectors with any ungated print (orphaned-memory-maint) stay out.
# Membership is a CONTRACT the tests check only loosely (the detector file merely contains
# `emit_once`), so adding an ungated print to a member makes that line print on EVERY fire --
# re-verify membership whenever a member detector is edited.
# oauth-login-needed is NOT a member: it only records owner remediation and prints nothing (TRDD-1J9B7MWO).
_SELF_DEDUPING_DETECTORS = frozenset({
    "host-load",
    "memgrep-binary-stale",
    "stale-index-lock",
    "system-daemon-runaway",
    "trdd-cross-card-blindspot",
})


def _local_day() -> str:
    return time.strftime("%Y-%m-%d")


def _prune_old_drift_keys(name: str) -> None:
    """Forget the seen keys of detector `name` that are not from today.

    WHY (TRDD-37H7QFSF): the key carries the local date, so yesterday keys can never match
    again; without pruning the seen-file would grow forever."""
    seen_file = state.state_dir() / _DRIFT_SEEN_FILE_NAME
    try:
        seen = seen_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    prefix = f"{name}:"
    today = f"{name}:{_local_day()}:"
    for key in seen:
        if key.startswith(prefix) and not key.startswith(today):
            dedupe.emit_forget(seen_file, key)


def _dedupe_drift_text(name: str, text: str) -> str:
    """Apply `_dedupe_drift_line` to every line of `text`, dropping suppressed repeats.

    A suppressed repeat is never silently gone, but it is also not worth re-announcing
    every single fire: the trailing summary line prints only when the SUPPRESSED COUNT
    INCREASED versus the previous fire -- never at zero, never when a condition cleared
    (the count going down or staying flat says nothing new the reader needs). The
    previous count is read from and written to a per-detector state file so the
    comparison survives across fires (TRDD-7ZMQSXO6)."""
    if not text:
        return text
    if name not in _SELF_DEDUPING_DETECTORS:
        _prune_old_drift_keys(name)
    kept: list[str] = []
    suppressed = 0
    for line in text.splitlines():
        out_line = _dedupe_drift_line(name, line)
        if out_line is not None:
            kept.append(out_line)
            # TRDD-0RTDZL56: both detector-output writes (the two sys.stdout.write calls) go through here; the dispatcher's own printed lines do not and are not recorded.
            _log_drift_printed(name, out_line)
        else:
            suppressed += 1
    count_file = state.state_dir() / f"drift-lines-suppressed-count-{name}.txt"
    previous = state.read_int_state(count_file, 0)
    if suppressed > previous:
        kept.append(
            f"({suppressed} drift line(s) unchanged since the last fire were not repeated)"
        )
    try:
        state.atomic_write(count_file, str(suppressed))
    except OSError:
        pass
    return "\n".join(kept) + "\n" if kept else ""


_MEMORY_MARKER_RE = re.compile(r"\[janitor-memory-([a-z0-9-]+)\]")


def _suppress_stale_memory_markers(text: str, *, force: bool = False) -> str:
    """Drop a bare `[janitor-memory-<chore>]` line whose claim pool is empty
    (TRDD-LDSCQ0NU / janitor#300), or every such line unconditionally when `force`.

    This is the RELAY-time gate, not a duplicate of the scheduler's own
    write-then-verify check in `memory-maintenance.py::_run` — that check reads its
    own write milliseconds after making it, so it can never see a record a PEER
    session's agent claims minutes later (issue #300's fire-2: the marker printed
    again with no unclaimed record left, per the reporter's own read of
    `global-state/`). The claim pool is PER-PROJECT: `state.state_dir()` resolves
    to `.janitor/state` under `$CLAUDE_PROJECT_DIR`, else `git rev-parse
    --show-toplevel` from cwd, else plain cwd (`scripts/lib/state.py:117-136`) — a
    claim step run from a DIFFERENT project than the one dispatch fired in reads a
    different pool and this gate cannot see it (tracked as TRDD-N1CPV1QV). This
    gate only covers the same-project peer-claimed race described above; THIS
    process re-checking the same-project pool right before the marker leaves the
    heartbeat is the latest point any machine code can still catch that race,
    before the session reading this stdout decides to spawn an agent.

    `force=True` is the interrupt-cooldown call site (TRDD-6P0KUSO9 addendum): a fire
    suppressed for the user's Esc/Ctrl-C must not spawn a memory-chore agent either,
    regardless of whether the pool is claimable — the disqualifier there is "the user
    is mid-interaction", not "a peer already claimed it", so the claim-pool lookup is
    skipped entirely and no MEMORY-MARKER-SUPPRESSED finding is recorded (this is
    expected behaviour every cooldown fire, not a scheduler/pool disagreement worth a
    finding).

    Reuses `memory_dispatch_claim.candidates()` + `payload_matches_chore` — the
    EXACT predicate `claim_one` applies — never a re-implementation of "claimable".
    Only `[janitor-memory-*]` lines are inspected; everything else in `text`
    (findings, other markers) passes through unchanged.

    TRDD-7ZMQSXO6 (a): BEFORE the pending-pool check above, also drop the marker
    while an UNEXPIRED CLAIMED record for the same chore already exists (same scope
    and root as the oldest pending record; every scope when no pending record exists) — the
    scheduler re-dispatching a chore whose earlier claim (by this session or a peer)
    hasn't expired yet must not spawn a second agent onto the same in-flight work.
    "Unexpired" reuses the EXACT age/threshold math
    `memory_dispatch_claim.expire_stale_claims` applies with `max_age_s=0` (the value
    its only real caller, `orphaned-memory-maint.py`, passes) — never a second,
    driftable definition of "still in flight". `memory_dispatch_claim.py` is owned by
    another in-flight worker and must not be touched here, so its private
    `_matching_records`/`CLAIMED_PREFIX`/`_STALE_CLAIM_FLOOR_S` are called directly
    (module-qualified) instead of adding a new public function there. A drop this way
    renders the age as `~Nmin` so `_dedupe_drift_text`'s elapsed-time token regex
    (`_DRIFT_ELAPSED_TOKEN_RE`) matches it and dedup applies via `dedupe.emit_once` —
    but that dedup is PERMANENT BY KEY, not a rolling window: once THIS chore's
    deferral has printed once on this project, `emit_once` never lets it print again
    for any LATER claim of that same chore (an `(Xh Ym)` render was never recognized
    by that regex, so dedup never triggered at all, which is the bug this fixed —
    but the fix means only the FIRST deferral is ever visible on stdout). Every
    deferral after the first is silent on stdout; only the `state.log_line` call
    below still records each one, so the deferral history survives in the log even
    though the printed line does not repeat.
    This is NOT an action: `_decision_fired` is left untouched — `_emit_quiet_if_idle`
    documents `[janitor-quiet]` as compatible with drift lines, and a deferral has
    nothing to spawn.
    """
    if not text or "[janitor-memory-" not in text:
        return text
    import orphaned_memory_maint as omm

    state_dir = state.state_dir()
    now = int(time.time())
    out: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        m = _MEMORY_MARKER_RE.fullmatch(stripped)
        if m is None or stripped != line:
            out.append(line)
            continue
        chore = m.group(1)
        if force:
            state.log_line(
                "dispatch",
                f"memory-dispatch: marker for {chore} suppressed — interrupt cooldown active",
            )
            continue
        deferred_age_s: int | None = None
        # WHY (janitor#366 / TRDD-7RVC9T6V): a claim blocks only the (scope, root) its spawned
        # agent would work, never the chore in every scope. The marker names only the chore, so
        # the target is the record claim_one hands out next (peek_one: oldest first, drained
        # records skipped). The marker carries no scope, so the target is inferred, and a peer may
        # claim or supersede it between this read and the dispatch; the claim step remains the
        # authority, not this target. The scope and root filter, and the expiry bound shared with
        # expire_stale_claims, live in memory_dispatch_claim so that both paths agree.
        target: dict | None = None
        target_path = memory_dispatch_claim.peek_one(state_dir, chore, now)
        if target_path is not None:
            try:
                target = json.loads(target_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:  # json.JSONDecodeError is a ValueError
                # WHY: a half-written or vanished pending file must not crash the heartbeat. The
                # marker falls back to the any-scope match, and the claim step still decides.
                state.log_line(
                    "dispatch",
                    f"memory-dispatch: pending record for {chore} unreadable ({exc}); matching claims of any scope",
                )
                target = None
        target_scope = "" if target is None else str(target.get("scope") or "")
        target_root = "" if target is None else str(target.get("root") or "")
        for _dispatch_id, payload in memory_dispatch_claim.claims_blocking_marker(
            state_dir, chore, target_scope, target_root
        ):
            threshold = memory_dispatch_claim.claim_threshold_s(state_dir, _dispatch_id, payload, now=now)
            age_s = omm.pending_age_s(payload, now=now)
            if age_s < threshold:
                deferred_age_s = age_s
                break
        if deferred_age_s is not None:
            state.log_line(
                "dispatch",
                f"memory-dispatch: marker for {chore} deferred — claim in flight ({deferred_age_s}s old)",
            )
            out.append(
                f"deferred [janitor-memory-{chore}]: a {chore} claim is still in "
                f"flight (~{deferred_age_s // 60}min)"
            )
            continue
        claimable = False
        for p in memory_dispatch_claim.candidates(state_dir):
            try:
                payload = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue  # unreadable candidate matches no chore — same treatment claim_one gives it
            if memory_dispatch_claim.payload_matches_chore(payload, chore):
                claimable = True
                break
        if claimable:
            out.append(line)
        else:
            state.log_line(
                "dispatch",
                f"memory-dispatch: marker for {chore} suppressed — claim pool empty (janitor#300)",
            )
            # SURFACE the disagreement too, not just the log line — a session reading
            # heartbeat stdout never sees state.log_line, so without this the scheduler
            # and the claim pool disagreeing is invisible outside /janitor-findings.
            # Dedup by (chore, local day) — same day-bucket convention as
            # `_phase_self_cost_alarm` / `_phase_heartbeat_renew` above: one record per
            # chore per day, not one per fire (the heartbeat can fire every few minutes).
            # ORDERING: `emit_once` both checks AND marks the key in one call, so marking
            # before `record()` runs meant a swallowed ledger failure permanently lost the
            # day's finding (the key was already "seen"). `dedupe.py` has no check-without-
            # marking primitive, so the day-key membership is read here directly (not
            # through the lock — worst case under a concurrent writer is one extra
            # `record()` call the same day, which is harmless); the key is marked seen
            # only AFTER `record()` returns without raising.
            today = datetime.now().astimezone().strftime("%Y%m%d")
            seen_file = state.state_dir() / "memory-marker-suppressed-seen.txt"
            key = f"{chore}@{today}"
            already_seen = seen_file.exists() and key in seen_file.read_text(encoding="utf-8").splitlines()
            if not already_seen:
                try:
                    findings_ledger.record(
                        sev="LOW", code="MEMORY-MARKER-SUPPRESSED", src="dispatch",
                        msg=f"[janitor-memory-{chore}] suppressed — claim pool empty (janitor#300)",
                        ref="",
                    )
                    dedupe.emit_once(seen_file, key, chore)
                except Exception:  # noqa: BLE001 - a ledger failure must never break the heartbeat
                    # why: a ledger failure must never break the heartbeat, so the broad catch stays; stderr reaches the agent every fire, so the skip goes to the log.
                    try:
                        state.log_line("dispatch", "memory-marker suppression record skipped")
                    except (OSError, RuntimeError, ValueError):  # why: log_line can raise RuntimeError (Path.expanduser in log_dir), OSError, or UnicodeEncodeError (a ValueError); a fail-open handler must not raise
                        pass
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


# D5 (TRDD-82JRK0CY): one funnel for every machine-authored heartbeat DECISION.
# `_decision_fired` records whether an ACTION marker (survival OR stacking) was emitted
# this fire, so _emit_quiet_if_idle can print the explicit [janitor-quiet] token on the
# idle path. It is a MODULE global reset at the top of main() (a fire is one process, but
# tests call main()/phases repeatedly in-process, so the reset is load-bearing).
_decision_fired = False
_fire_degraded: list[str] = []  # detector names that failed this fire (TZBTDF56)


def _emit_decision(marker: str, payload_lines: Iterable[str] = ()) -> None:
    """Emit ONE machine-authored heartbeat decision and mark the fire non-quiet.

    Prints the bare `[janitor-...]` token on its own line — byte-identical to the
    pre-D5 bare form the protocol rule and the baked SKILL.md step-3 fallback
    exact-match — then each payload line ROUTED THROUGH `_defang_foreign_markers`
    first, then sets the module-level `_decision_fired` sentinel.

    Two invariants this helper enforces:

    * CARDINAL (survival): it FLUSHES AT THE POINT OF DECISION. Every survival / action
      phase calls it at its existing print site, IMMEDIATELY, before its own `return`.
      It must NEVER be relocated to a single batched emit at end-of-main() — an
      early-returning survival fire (resume / self-disarm) would then strand an
      unflushed marker = a silent overnight stall. The bare bracket token stays the
      SOLE authorization carrier; there is no forgeable `ACTION:` keyword field.
    * DEFANG (forgery): the bare `marker` is trusted (machine-authored) and printed
      raw, but every PAYLOAD line is untrusted-shaped (an agent description from
      `_pending_agent_directive_lines`, a resume-directive) — so each is defanged with
      a NON-owner detector name, neutralizing any reserved marker forged into a
      main()-assembled envelope (closing the gap where defang only wrapped
      `_run_detector` output, never main()'s payload).
    """
    global _decision_fired
    print(marker)
    for line in payload_lines:
        # "dispatch" owns no reserved marker → every reserved token in the payload is
        # defanged to ⟦janitor-…⟧. Non-marker prose is returned unchanged (fidelity).
        print(_defang_foreign_markers("dispatch", line))
    _decision_fired = True


def _emit_quiet_if_idle() -> None:
    """Print the explicit `[janitor-quiet]` token iff no action decision fired this fire.

    Called immediately before the terminal NO-ACTION `return 0`. It makes the most-common
    (quiet) path an unmistakable token instead of ambiguous empty stdout — a quiet fire is
    now distinguishable from a stub that never ran or a swallowed line. `[janitor-quiet]`
    MAY coexist with detector drift lines: it means "no ACTION this fire", not "nothing to
    surface". The genuinely-silent skips (the informational-notice early returns) are left
    byte-silent on purpose and never reach here.

    TRDD-I63GQJTK: right after the token, `_phase_background_worker_progress()` gets its one
    chance to say whether background work explains the silence — a session with an in-flight
    worker looked identical to a stalled one from the owner's seat (35 minutes of
    `[janitor-quiet]` while a background worker ran real tests). It is a no-op (prints
    nothing) for a genuinely idle session, so the zero-noise contract holds.
    """
    global _fire_degraded
    if not _decision_fired:
        print("[janitor-quiet]")
        _phase_background_worker_progress()
        if _fire_degraded:
            # #342: the suffix names the non-action. An autonomous reader asks "should I fix this?"
            # of a bare status line and escalates (project memory
            # status-lines-to-autonomous-readers-cause-escalation); the entries themselves are
            # already limited to failure-state changes by _track_detector_streak.
            print(
                f"degraded: {', '.join(_fire_degraded)} "
                "(informational; not a task - do not investigate unless asked)"
            )


# TRDD-P64SR014: a detector the dispatcher kills or cannot start protects nothing, yet
# dispatch.log was the only trace (25 timeouts in one rotation, unseen). Three failed passes in a
# row become ONE HIGH ledger finding + drift line per episode; the next ok pass records recovery.
_DETECTOR_FAIL_STREAK = 3


def _track_detector_streak(name: str, outcome: str) -> None:
    """Count consecutive dispatcher-visible failures of `name`; alert once at the Kth.

    WHY it counts PROCESS-level failures only (killed, crashed, unspawnable), not semantic ones:
    the dispatcher sees just the exit code and the timeout. Any outcome NOT starting with
    `error:` (`ok`, `applied`, `declined:<why>`) is a pass that ran, so it resets the streak.
    A detector that self-records `declined:` and then exits non-zero is reported by the dispatcher
    as `error:rc=N` and would count; a grep of scripts/detectors on 2026-10-17 found no detector
    recording a `declined` outcome via state.record_outcome (none exist), so today nothing is
    miscounted.
    spawn-failed is not cadence-gated (`_mark_detector_ran` is skipped), so it counts every fire
    and K=3 can trip in ~15 min on a transient missing interpreter; accepted, because the
    DETECTOR-RECOVERED row records the recovery.
    The `== K` crossing (never `>=`) is the dedupe: findings_ledger.record has none and the ledger
    has no resolve record, so exactly one row per failure episode. The stamp is written BEFORE
    the print so a crash in between cannot re-alert on every pass. The stamp is separate from
    last-outcome-<name>.ts, which must never feed DUE; nothing here is read by `_detector_is_due`.
    Two concurrent sessions can race the read-modify-write (off-by-one or a duplicate row);
    accepted. Fail-open: it must never break the heartbeat.
    """
    global _fire_degraded
    try:
        stamp = state.state_dir() / f"detector-fail-streak-{name}.ts"
        prev_outcome = ""
        try:
            parts = stamp.read_text(encoding="utf-8").split(None, 1)
            count = int(parts[0])
            prev_outcome = parts[1].strip() if len(parts) > 1 else ""
        except (OSError, ValueError, IndexError):
            count = 0  # missing or garbled stamp = no streak
        if not outcome.startswith("error:"):
            if not stamp.exists():
                return
            stamp.unlink(missing_ok=True)
            if count >= _DETECTOR_FAIL_STREAK:
                findings_ledger.record(
                    sev="LOW", code="DETECTOR-RECOVERED", src=name,
                    msg=f"detector '{name}' recovered after {count} failed passes",
                )
            return
        count += 1
        # TZBTDF56 + #342: the per-fire degraded signal is fed HERE because this function is the
        # single chokepoint every error outcome passes through (_record_default_outcome and the
        # guard-branch-protection direct path both call it), so one insertion covers every
        # detector. It is fed only when the failure STATE CHANGES: the first failure of an
        # episode (count == 1, which also holds again after a recovery removed the stamp) or a
        # different outcome than the previous pass. The previous form appended on every error, so
        # a detector failing on each fire (ticket-dispatch runs every 300 s) repeated one
        # unchanged `degraded:` line into the agent context per fire - the repeat #342 item 1
        # reports. A persistent failure is still reported once more as the HIGH DETECTOR-FAIL
        # finding at the Kth pass below, and every pass keeps writing the outcome stamp.
        if count == 1 or outcome != prev_outcome:
            _fire_degraded.append(f"{name}={outcome}")
        state.atomic_write(stamp, f"{count} {outcome}")
        if count == _DETECTOR_FAIL_STREAK:
            line = findings_ledger.record(
                sev="HIGH", code="DETECTOR-FAIL", src=name,
                msg=f"detector '{name}' failed {_DETECTOR_FAIL_STREAK} passes in a row ({outcome}); not completing",
            )
            if line:
                sys.stdout.write(line + "\n")
    except (OSError, ValueError):
        # #342 fail-open: a state error must not hide the failure itself. Two cases reach here:
        # state_dir() raised before the append, or the stamp write raised after an unchanged
        # failure skipped the append. In the second case the stamp never advances, so the
        # failure is announced on every pass while the state stays unwritable; accepted, since an
        # unwritable state dir is itself worth seeing. The membership test avoids a second entry
        # when the append already ran on this pass.
        if outcome.startswith("error:") and f"{name}={outcome}" not in _fire_degraded:
            _fire_degraded.append(f"{name}={outcome}")


def _record_default_outcome(name: str, outcome: str, started: int) -> None:
    """Dispatcher-side outcome default (TRDD-COQN6KVA) — the detector's own record wins.

    A detector that called `state.record_outcome` during THIS pass (its stamp epoch >=
    `started`) already said something more precise than the dispatcher can (`declined:<why>`,
    `applied`); overwriting it with a generic `ok` would erase exactly the distinction the
    stamp exists to make. Only when the detector said nothing does the dispatcher write the
    coarse truth it can see: exit code + timeout. Best-effort like the stamp itself.
    """
    # First, before the early return below: the streak counts every pass, including those where the
    # detector wrote its own outcome stamp (TRDD-P64SR014).
    _track_detector_streak(name, outcome)
    try:
        p = state.state_dir() / f"last-outcome-{name}.ts"
        if p.is_file():
            first = p.read_text(encoding="utf-8").split(None, 1)[0]
            if int(first) >= started:
                return
    except (OSError, ValueError, IndexError):
        pass
    state.record_outcome(name, outcome)


def _run_detector(name: str, interval: int, *, cooldown_active: bool = False) -> None:
    """Run one due detector and route its output according to source identity.

    THE DUE CHECK STAYS HERE. The caller's own due-check (the pressure
    gate's PRECONDITION) does not replace it: that one decides only whether
    the GATE applies, and this one owns the run itself. A detector that is
    not due does NOT run and does NOT stamp last-run — the two checks read
    the same stamp and agree.

    THE SIGNATURE IS UNCHANGED from before the pressure gate existed. A
    caller that REPLACES this function — the tests do, with a stand-in of
    the historical signature — must not have to learn a new keyword
    argument to keep working, so the gate's verdict is injected nowhere
    into this function's contract.
    """
    script = _HERE / "detectors" / f"{name}.py"
    if not script.is_file():
        state.log_line("dispatch", f"detector {name!r} missing at {script}")
        return
    if not os.access(script, os.X_OK):
        try:
            script.chmod(script.stat().st_mode | 0o111)
            state.log_line("dispatch", f"detector {name!r} was not executable -- fixed (chmod +x)")
        except OSError as exc:
            state.log_line("dispatch", f"detector {name!r} not executable and chmod failed: {exc}")
            return
    if not _detector_is_due(name, interval):
        return
    timeout = state.coerce_int(os.environ.get("CLAUDE_PLUGIN_OPTION_DETECTOR_TIMEOUT"), 120)
    started = int(time.time())
    try:
        proc = subprocess.run(
            [str(script), "--one-shot"],
            env={**os.environ, tickets.EMIT_ENV: "1"},
            stdout=subprocess.PIPE,
            # WHY (TRDD-5SDNA4RL): stderr is piped too, so markers on it are defanged. An inherited stderr
            # reaches the Bash tool result unfiltered and the model cannot tell stdout from stderr (probe-confirmed).
            # errors="replace": a non-UTF-8 byte on stderr must not raise out of the heartbeat.
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        state.log_line("dispatch", f"detector {name!r} timed out after {timeout}s -- killed")
        partial_raw = exc.stdout
        partial: str | None
        if isinstance(partial_raw, bytes):
            partial = partial_raw.decode("utf-8", "replace")
        else:
            partial = partial_raw
        if partial:
            partial = _exclude_control_plane_output(name, partial)
            sys.stdout.write(
                _dedupe_drift_text(
                    name,
                    _quiet_filter(
                        name,
                        _drop_suppressed_lines(_defang_foreign_markers(name, partial)),
                    ),
                )
            )
            sys.stdout.flush()
        _reemit_stderr(name, exc.stderr)
        _record_default_outcome(name, "error:timeout", started)
        _mark_detector_ran(name)
        return
    except OSError as exc:
        state.log_line("dispatch", f"detector {name!r} spawn failed: {exc}")
        _record_default_outcome(name, "error:spawn-failed", started)
        return
    if proc.stdout:
        out = _exclude_control_plane_output(name, proc.stdout)
        if name == "memory-maintenance":
            out = _suppress_stale_memory_markers(out, force=cooldown_active)
        sys.stdout.write(
            _dedupe_drift_text(
                name,
                _quiet_filter(
                    name,
                    _drop_suppressed_lines(_defang_foreign_markers(name, out)),
                ),
            )
        )
        sys.stdout.flush()
    _reemit_stderr(name, proc.stderr)
    if proc.returncode != 0:
        state.log_line("dispatch", f"detector {name!r} exited non-zero")
        _record_default_outcome(name, f"error:rc={proc.returncode}", started)
    else:
        _record_default_outcome(name, "ok", started)
    _mark_detector_ran(name)


def _phase_globally_disarmed() -> bool:
    """Return True if the MACHINE-WIDE kill-switch is set (/janitor-global-disarm).

    The kill-switch is the TRUE STOP — it makes the global daemon EXIT and per-session
    heartbeats stop re-spawning it (TRDD-a3fa4d5d). When set, main() emits a bare
    [janitor-self-disarm] marker so THIS session DELETES its own heartbeat cron.

    WHY self-disarm and not the old silent short-circuit (TRDD-NJ22HNC3): a cron FIRE is a
    full Claude turn that re-reads the whole session context (~618k cached tokens, billed at
    the 0.1x cache-read rate — NOT free) BEFORE any detector runs. Silencing the detectors
    saved nothing — the expensive fire still happened every 5 min in every armed session, the
    user-reported "many janitors still running / token bleed". The only way a fire costs zero
    is to STOP FIRING, i.e. delete the cron (TRDD-RQ9FIFX6). `/janitor-global-arm` clears it.

    This is now the ONLY machine-wide stop. The softer global PAUSE that used to sit beside it
    (daemon alive but idle, heartbeats no-op) is gone with the rest of the off-switches — a stop
    that leaves everything running while doing nothing is indistinguishable from a healthy fleet
    from the outside, which is the exact shape of the incident. A disarm is loud and total: the
    cron is deleted, so a disarmed session cannot be mistaken for a working one."""
    if gs.kill_switch_present():
        state.log_line("dispatch", "global-disarm (kill-switch) set -> emit [janitor-self-disarm]")
        return True
    return False


def _resolve_heartbeat_mode() -> str:
    """Resolve what THIS fire does: 'full' | 'stop'.

    - 'stop' (a machine-wide /janitor-global-disarm): self-disarm — delete this cron so a
      fire costs zero (TRDD-RQ9FIFX6); the right choice for LONG idle, where one 1.0x
      context rewrite on return beats many 0.1x cache-read fires.
    - 'full': the normal heartbeat — cache refresh + DUE detectors + daemon.

    MAINTENANCE used to be a third mode and is GONE (owner directive 2026-07-31, the same
    ruling that removed pause and `keep-going-off`). It kept the cron firing and the daemon
    resident while doing none of the work, so from every outside vantage point — a process
    list, a cron list, a daemon heartbeat — a quiesced fleet was indistinguishable from a
    healthy one. That is the exact shape that let a project sit silently disabled for two
    weeks. Cost pressure is answered by the dynamic cadence tier (which slows fires without
    stopping work) and by a drift line naming the spend, never by a mode that switches the
    detectors off. DISARM survives as the only stop because it is the opposite of silent:
    the cron is deleted, so a disarmed session cannot be mistaken for a working one."""
    if _phase_globally_disarmed():
        return "stop"
    return "full"


def _sweep_retired_sentinels() -> None:
    """Delete the RETIRED per-project control sentinels if any are still on disk.

    Pause, maintenance mode, and the self-budget's maintenance flag are all gone (owner
    directive 2026-07-31). Nothing reads these files any more, so this is not a behaviour
    gate — it is the MIGRATION half, and it is load-bearing: real hosts carry these flags
    right now and the levers that used to lift them went away with the switches. Left
    behind, `maintenance-mode` makes the next person to inspect the state dir believe the
    project is still quiesced; `paused` was worse still, because it supported an INDEFINITE
    hold (`paused_until == 0` meant "until someone unpauses") — a project skipping every
    fire, forever, with only a log line nobody reads to say so. Best-effort; never raises."""
    sd = state.state_dir()
    for name in state.RETIRED_SENTINELS:
        try:
            (sd / name).unlink(missing_ok=True)
        except OSError:
            pass


# TRDD-R8DRK3DG: attribution logs are exempt from the age sweep. Investigations happen on hosts
# that have been idle since the release, so a 30-day mtime sweep would delete the evidence.
# The bound is log_line's 1 MiB rotation (.log.1 is overwritten on rotation — never swept, not
# never deleted); an abandoned project keeps at most ~2 MiB of it.
_ATTRIBUTION_LOG_STEMS = ("version-update",)


def _sweep_old_files(
    root, suffixes: tuple[str, ...], cutoff: float, exempt_stems: tuple[str, ...] = ()
) -> None:
    """Unlink files directly under `root` whose name ends with one of `suffixes`
    and whose mtime predates `cutoff`. Never recurses, never raises. A file named
    `<stem>.log` or `<stem>.log.1` for a stem in `exempt_stems` is never touched."""
    if not root.is_dir():
        return
    exempt = {f"{stem}{ext}" for stem in exempt_stems for ext in (".log", ".log.1")}
    for f in root.iterdir():
        if not f.is_file() or not f.name.endswith(suffixes) or f.name in exempt:
            continue
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
        except (FileNotFoundError, OSError):
            pass


def _phase_log_retention() -> None:
    """Bound .janitor/logs/ + .janitor/state/ growth. Fires at most once per LOCAL day.

    Successive heartbeats inside the same day re-read the stamp and skip
    the cleanup; the cost per fire is one stat() + one string compare.
    """
    days = state.coerce_int(os.environ.get("CLAUDE_PLUGIN_OPTION_LOG_RETENTION_DAYS"), 30)
    if days <= 0:
        return
    stamp = state.state_dir() / "log-retention-last-day.txt"
    today = datetime.now().astimezone().strftime("%Y%m%d")
    prev = ""
    try:
        prev = stamp.read_text().strip()
    except (FileNotFoundError, OSError):
        pass
    if prev == today:
        return

    _sweep_old_files(
        state.log_dir(), (".log", ".log.1"), time.time() - (days * 86400), _ATTRIBUTION_LOG_STEMS
    )

    # F21 (wikimem audit): sweep dead per-session STATE files on the same daily
    # gate. .janitor/state/ accumulates per-session seen-files (e.g. the
    # memorize-nudge `memorize-nudge-session-<key>.txt` dedupe files),
    # fingerprint keys, and cadence stamps for sessions/detectors that no longer
    # exist — nothing ever pruned them (this phase cleaned only logs/). An
    # mtime-age sweep is safe BECAUSE every in-use file is rewritten on use
    # (fresh mtime): only files nothing touched for the whole window are dead.
    # Deliberately limited to *.txt / *.ts — control FLAGS (*.flag and the
    # retired sentinels) are NEVER swept here: deleting a flag changes
    # behavior, while deleting a stale stamp/seen-file only makes a detector due
    # again or re-emits an old finding once (fail-toward-run).
    state_days = state.coerce_int(os.environ.get("CLAUDE_PLUGIN_OPTION_STATE_RETENTION_DAYS"), 45)
    if state_days > 0:
        _sweep_old_files(state.state_dir(), (".txt", ".ts"), time.time() - (state_days * 86400))
        # F2 residue: the pre-fix MACHINE-WIDE round-robin cursor is dead state
        # now that the cursor is per-project — remove the orphan, best-effort.
        try:
            (gs.global_state_dir() / "memory-maint-rr-cursor.ts").unlink(missing_ok=True)
        except OSError:
            pass
    state.atomic_write(stamp, today)


def _pending_agent_directive_lines() -> list[str]:
    """W1 (TRDD-82OP4EN9): SendMessage-resume lines for in-flight background agents.

    Lists EVERY non-stopped agent, unconditionally — used by `_phase_compact_resume`
    and `_phase_clear_resume`, the two moments the session's OWN memory of its
    background agents is wiped. TRDD-2MLFZ7DL sub-step 5's stale-only filter is
    deliberately NOT applied here (review finding, TRDD-2MLFZ7DL phase-R): a
    live-but-momentarily-quiet agent (transcript untouched for a few minutes, well
    within a normal turn) would otherwise be silently dropped from the one cue whose
    entire job is "here's what you were running" — see `_pending_agent_directive_lines_stale_only`
    for the narrower filtered variant the acceptance criterion actually asked for
    (the RATE-LIMIT resume list specifically).

    Lazy import + blanket except: the resume phases are the load-bearing
    night-survival path — a manifest bug must degrade to "no agent lines",
    never kill the [janitor-resume] emission itself.
    """
    try:
        import pending_agents  # noqa: PLC0415 - lazy: fail-open when lib is absent

        return pending_agents.directive_lines()
    except Exception:  # noqa: BLE001
        return []


def _pending_agent_directive_lines_stale_only() -> list[str]:
    """TRDD-2MLFZ7DL sub-step 5: names only agents `pending_agents.stale_agents(...)`
    returns (dead or stale) — used ONLY by `_phase_rate_limit_recovery`, the exact
    scope the acceptance box named ("the rate-limit resume list only names agents
    whose transcript is stale or absent"). Unlike a compact/clear resume, a rate-limit
    recovery does not wipe the session's own memory of what it was running, so there
    is no symmetrical reason to widen this to every non-stopped agent.

    Lazy import + blanket except, same fail-open contract as the sibling above."""
    try:
        import pending_agents  # noqa: PLC0415 - lazy: fail-open when lib is absent

        now = int(time.time())
        threshold = _keep_going_agent_stale_threshold()
        entries = pending_agents.load_pending(now)
        stale = pending_agents.stale_agents(entries, now, threshold)
        return pending_agents.directive_lines(now, entries=stale)
    except Exception:  # noqa: BLE001
        return []


def _spend_pending_agent_nudges() -> None:
    """Charge the nudge budget for the keep-going pulse's COUNT advertisement. Fail-open.

    Lazily imported like every other `pending_agents` touch here, so a missing lib degrades
    to "no spend" instead of killing the heartbeat. See `pending_agents.spend_nudges` for why
    the count path has to pay at all."""
    try:
        import pending_agents  # noqa: PLC0415 - lazy: fail-open when lib is absent

        # THROTTLED: this pulse fires every ~5 min, and charging it unthrottled evicted a LIVE
        # agent in ~15 min (3 nudges x 5 min). See `pending_agents.NUDGE_MIN_INTERVAL_S`.
        pending_agents.spend_nudges(min_interval=pending_agents.NUDGE_MIN_INTERVAL_S)
    except Exception:  # noqa: BLE001 - a manifest bug must never break a fire
        # why: a manifest bug must never break a fire, so the broad catch stays; stderr reaches the agent every fire, so the skip goes to the log.
        try:
            state.log_line("dispatch", "pending-agent nudge spend skipped")
        except (OSError, RuntimeError, ValueError):  # why: log_line can raise RuntimeError (Path.expanduser in log_dir), OSError, or UnicodeEncodeError (a ValueError); a fail-open handler must not raise
            pass


def _pending_agent_count() -> int:
    """W4 (TRDD-82OP4EN9): how many background agents the manifest lists. Fail-open 0.

    Counts every non-`stopped` agent — used by the resume nudge (an agent that DIED must
    still be named for a SendMessage-resume, janitor-spawned or not — and a WEEK-old
    corpse is still worth naming, which is exactly why this count must not drive the
    cadence). An entry a session deliberately `TaskStop`-killed is excluded (TRDD-PGN5XSHA
    — a corpse is worth naming, a decision the session just made is not).
    The CADENCE probe uses `_fresh_external_agent_count` instead (TRDD-CI6ZTNB9)."""
    try:
        import pending_agents  # noqa: PLC0415 - lazy: fail-open when lib is absent

        return len(pending_agents.load_pending())
    except Exception:  # noqa: BLE001
        return 0


def _fresh_external_agent_count(now: int, state_dir: Path | None = None) -> int:
    """Background agents that are EXTERNAL and RECENT — the count the cadence FAST
    probe must use.

    EXTERNAL (TRDD-CI6ZTNB9 / issue #89): a janitor-spawned memory/security agent is
    housekeeping the janitor queued, not a time-sensitive wait. Counting it makes the
    controller react to a signal it produces — two wasted re-arm turns per memory
    chore. A USER-spawned background agent still counts.

    RECENT (2026-08-04): reported within `_RESUME_RECENCY_WINDOW_S`. Without the age
    bound a DEAD agent is indistinguishable from a working one for a full week,
    because nothing clears a manifest entry except the 7-day sweep — see
    `_cadence_active_waiting` for the measurement that forced this.

    Fail-open 0 — a controller that cannot read the manifest must fall back to the
    CHEAP tier, never pin the expensive one.

    `state_dir` pins WHOSE manifest is counted. None = the ambient session (the
    in-session cadence controller counting its own agents — the original consumer).
    A caller judging a DIFFERENT project (the external-clear watcher, the future
    daemon fleet walk) must pass that project's state dir: the ambient default here
    let THIS session's in-flight review-workflow agents flip an unrelated fixture
    project's clear verdict to active-waiting and block a release at the test gate
    (2026-08-08). The resume/directive branches of `_cadence_active_waiting` always
    took `sd` — this count was the one branch that ignored it."""
    try:
        import pending_agents  # noqa: PLC0415 - lazy: fail-open when lib is absent

        return sum(
            1
            for e in pending_agents.pending_external(now, state_dir=state_dir)
            if 0 <= now - int(e.get("ts", 0)) < _RESUME_RECENCY_WINDOW_S
        )
    except Exception:  # noqa: BLE001
        return 0


# TRDD-I63GQJTK: a quiet fire with background work in flight looked identical, from the
# owner's seat, to a stalled session (owner, 2026-09-23: "you stopped again? and the janitor
# is the one supposedly tasked with guarantee continuity"). "Cause and threshold" (the card's
# own review note) fixes the AND-condition at 15 minutes with no transcript activity AND no
# running child process — long enough that a full test run (its own example: 9 minutes) never
# false-positives, short enough to still catch a genuinely dead worker inside one session.
_BACKGROUND_STALL_THRESHOLD_S = 15 * 60


def _worker_reported_activity_age_s(entry: dict, now: int) -> int:
    """Seconds since this worker's newest OBSERVABLE activity — for the progress line's
    human-readable "newest activity ... ago" only (see `_worker_is_stalled` for the actual
    stall predicate, which additionally treats a running tool call as activity).

    The newest transcript write, or — before a transcript exists at all (the
    SubagentStart-to-first-turn gap `pending_agents.resolve_transcript` documents) — the time
    the worker was spawned, so a worker that has not had a chance to write anything yet does
    not report as ancient."""
    try:
        import pending_agents  # noqa: PLC0415 - lazy: fail-open when lib is absent

        path = pending_agents.resolve_transcript(entry)
    except Exception:  # noqa: BLE001
        path = ""
    if path:
        try:
            return max(0, now - int(Path(path).stat().st_mtime))
        except OSError:
            pass
    ts = entry.get("ts", 0)
    return max(0, now - int(ts)) if isinstance(ts, int) else 0


def _worker_is_stalled(entry: dict, now: int) -> bool:
    """True iff this worker has shown no observable activity for more than
    `_BACKGROUND_STALL_THRESHOLD_S` — TRDD-I63GQJTK's 15-minute AND-condition.

    Reuses `pending_agents.agent_is_live` rather than re-deriving its logic: a fresh
    transcript write IS "transcript activity", and its "last transcript entry is an
    unanswered tool_use" check IS "a running child process" from what this out-of-process
    cron fire can observe — a long Bash call (the card's own example: a 9-minute full test
    run) writes nothing to the transcript while it runs, so treating that tool-wait as
    activity is exactly what keeps a live full-suite run from being flagged. Passing
    `_BACKGROUND_STALL_THRESHOLD_S` as `agent_is_live`'s `stale_s` also folds in its existing
    ~25-minute hard ceiling on the tool-wait grace (`KEEP_GOING_TOOL_WAIT_S`), so a transcript
    permanently stuck on an unanswered tool_use does not read as "live" forever.

    Guarded by the entry's own spawn time (`ts`) first: a worker whose transcript file does
    not exist yet makes `agent_is_live` return False immediately (no transcript to check at
    all), which would flag a stall seconds after spawn without this floor — a worker cannot
    have been silent for 15 minutes when it was spawned 15 seconds ago. This guard is
    unconditional on age alone (review finding, TRDD-I63GQJTK): ANY worker younger than
    `_BACKGROUND_STALL_THRESHOLD_S`, not only one with no transcript yet, gets the same grace
    — deliberately, since the alternative (checking transcript existence instead of age)
    would flag a worker whose first tool_use appears dead within its first 15 minutes, which
    is exactly the false-positive the threshold exists to prevent.
    """
    ts = entry.get("ts", 0)
    spawn_age = now - int(ts) if isinstance(ts, int) else 0
    if spawn_age <= _BACKGROUND_STALL_THRESHOLD_S:
        return False
    try:
        import pending_agents  # noqa: PLC0415 - lazy: fail-open when lib is absent

        return not pending_agents.agent_is_live(entry, now, _BACKGROUND_STALL_THRESHOLD_S)
    except Exception:  # noqa: BLE001 - a manifest bug must never manufacture a false stall
        return False


def _minutes_ago_phrase(age_s: int) -> str:
    """`under 1 min` / `N min` / `N h` — a tiny local formatter. `findings_ledger._age_phrase`
    does the same job but is module-private; reimplementing three lines beats importing a
    private helper across a module boundary."""
    if age_s < 60:
        return "under 1 min"
    if age_s < 3600:
        return f"{age_s // 60} min"
    return f"{age_s // 3600} h"


def _record_worker_stall(age_s: int, agent_id: str) -> None:
    """The findings-ledger half of a stall: one LOW entry, deduped per worker per local day
    (same shape as `_phase_self_cost_alarm`'s dedupe) so an ongoing stall re-alarms once a day
    instead of on every ~5-minute quiet fire. `agent_id` is used ONLY as the dedupe key, never
    printed — the heartbeat protocol forbids an id on a quiet-fire line."""
    sd = state.state_dir()
    today = datetime.now().astimezone().strftime("%Y%m%d")
    line = dedupe.emit_once(
        sd / "background-worker-stall-seen.txt",
        f"{agent_id}@{today}",
        f"a background worker has been silent for {age_s // 60} min with no running tool "
        f"call — see /janitor-findings.",
    )
    if line is not None:
        print(line)
        # LOW: an advisory, not a defect — the print above is already the human surface, so
        # `notify` stays None (same reasoning as `_phase_self_cost_alarm`). This call is
        # already gated by the SAME dedupe.emit_once() above as the print, so the ledger
        # entry lands exactly when the line does — once per worker per local day, not on
        # every ~5-minute quiet fire. record()'s return is ignored; it is the OTHER
        # (actor="human") re-print suppression this call does not use.
        findings_ledger.record(
            sev="LOW", code="WORKER-STALLED", src="background-worker-progress",
            msg=f"background worker silent {age_s}s, no running tool call", ref="",
        )


def _phase_background_worker_progress() -> None:
    """TRDD-I63GQJTK: on an otherwise-quiet fire, say whether background work explains the
    silence instead of leaving the owner to read a stalled session from nothing.

    Called from `_emit_quiet_if_idle`, AFTER it prints `[janitor-quiet]` — this phase never
    runs on a fire that already took an action (that fire already has something to show for
    itself, so a progress line would be redundant).

    Three outcomes:
      * no pending agents at all → print nothing (the zero-noise contract for a genuinely
        idle session — acceptance box step 3).
      * at least one RUNNING (not stalled) agent → exactly ONE progress line: a count and how
        long ago the newest activity was, no ids, no paths, no file names (the protocol's
        "never print a path, an id, or a state-file name" line applies here same as anywhere
        else on a quiet fire) — acceptance box step 1. A stalled worker is NOT counted as
        running (TRDD-4P8R2JLQ).
      * a stalled worker → one findings-ledger line per stalled worker (deduped per day) —
        acceptance box step 2.

    Reuses `pending_agents.load_pending` (read-only) — NOT `_pending_agent_directive_lines`
    (which spends a nudge from the resume budget on every listing, see its own docstring):
    this phase fires on every quiet heartbeat (~5 min), and nudging that often would evict a
    live agent from the `[janitor-resume]` listing in three fires flat — the exact bug
    `NUDGE_MIN_INTERVAL_S` exists to prevent — for a feature that has nothing to do with
    resume. This IS "whatever source `_pending_agent_directive_lines` uses" per the card: the
    `pending_agents` manifest, not that function's nudge-charging side effect.

    SCOPE (review finding, TRDD-I63GQJTK): this manifest only tracks Agent-tool subagents
    (written by `on-subagent-start.py`/`on-subagent-stop.py`) — the repo has no mechanism
    tracking a raw `Bash(run_in_background: true)` shell at all. A session waiting only on
    such a shell, with no Agent-tool subagent in flight, still shows nothing here and still
    prints only `[janitor-quiet]`. Extending coverage to background shells would need new
    tracking infrastructure (a hook + manifest, mirroring `pending_agents.py`) — out of scope
    for this card, which the owner's report and the card's own example ("a background worker
    was implementing and running real-transcript acceptance tests") both describe as an
    Agent-tool worker.
    """
    try:
        import pending_agents  # noqa: PLC0415 - lazy: fail-open when lib is absent

        now = int(time.time())
        entries = pending_agents.load_pending(now)
    except Exception as exc:  # noqa: BLE001 - a quiet-fire nicety must never break a fire
        state.log_line("dispatch", f"background-worker progress failed: {exc}")
        return
    if not entries:
        return

    # WHY only non-stalled workers are counted (TRDD-4P8R2JLQ): this quiet-fire phase never
    # spends nudges, so a dead worker with one spent nudge sat in the manifest for hours and
    # every fire told the owner "1 background worker running" about a corpse. A stalled
    # worker is reported through the stall finding below, never as running.
    stalled = [e for e in entries if _worker_is_stalled(e, now)]
    running = [e for e in entries if e not in stalled]
    if running:
        n = len(running)
        newest_age = min(_worker_reported_activity_age_s(e, now) for e in running)
        print(
            f"{n} background worker{'s' if n != 1 else ''} running; "
            f"newest activity {_minutes_ago_phrase(newest_age)} ago"
        )

    for entry in stalled:
        agent_id = str(entry.get("agentId", "") or "")
        _record_worker_stall(_worker_reported_activity_age_s(entry, now), agent_id)


def _phase_rate_limit_recovery() -> bool:
    """Emit a generic resume decision when the rate-limit marker clears."""
    flag = state.state_dir() / "rate-limited.flag"
    if not flag.is_file():
        return False

    since_file = state.state_dir() / "rate-limited-since.ts"
    now = int(time.time())
    # WHY (TRDD-JWIGGMH0): duration and API/rate-limit explanations are control-plane
    # telemetry. The agent needs only the continuation instruction and exact pending directives.
    _emit_decision(
        "[janitor-resume]",
        ["Resume the previous pending task.", *_pending_agent_directive_lines_stale_only()],
    )

    sd = state.state_dir()
    for p in (
        flag,
        since_file,
        sd / "resume-after-compact.flag",
        sd / "resume-after-compact.ts",
    ):
        try:
            p.unlink()
        except FileNotFoundError:
            pass
    _stamp_resume(sd, now)
    return True


def _session_transcript_path() -> Path | None:
    """The current cron fire's OWN transcript, or None when the session is unknown.

    dispatch.py runs from the cron stub with no hook payload, so there is no
    `transcript_path` handed in the way a hook gets one. `CLAUDE_CODE_SESSION_ID`
    (the same env var `_phase_clear_resume` already reads) is the only session
    identity a fire has; transcripts live at `~/.claude/projects/<slug>/<session-id>.jsonl`,
    `memory_scopes.project_slug` being the ONE shared slug rule (do not re-derive it here).
    Best-effort: a missing env var or a transcript absent on disk both resolve to None so
    `recently_interrupted` can fail open rather than guess at a session (TRDD-6P0KUSO9).
    """
    session_id = os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
    if not session_id:
        return None
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    slug = memory_scopes.project_slug(project_dir)
    path = Path.home() / ".claude" / "projects" / slug / f"{session_id}.jsonl"
    return path if path.is_file() else None


def _phase_interrupt_cooldown() -> bool:
    """Return True if this fire is in the post-Esc/Ctrl-C cooldown window.

    TRDD-6P0KUSO9 (narrowed by its addendum): a heartbeat fire that lands seconds after
    the owner hit Esc must not restart work underneath them — but "work" means the
    CUE-emitting phases (clear-resume, compact-resume, the proactive-idle-compact and
    idle-clear nudges, the keep-going nudge), not the whole fire. `main()` skips exactly
    those when this returns True; the detector roster, the presence breadcrumb, and the
    fire-epoch log line all still run — a cooldown is not blindness. The memory-chore
    detector still runs too, but `_run_detector` forces every `[janitor-memory-*]`
    marker in its output off (see `_suppress_stale_memory_markers(force=True)`), since
    spawning a memory-chore agent is exactly the kind of "work restarting underneath the
    owner" this cooldown exists to prevent.

    Does NOT print `[janitor-quiet]` itself any more — that decision is deferred to
    `main()`'s own end-of-fire `_emit_quiet_if_idle()` call, because a detector that
    still runs during the cooldown might yet fire a real action this same turn (in
    which case a quiet token printed here would already be a lie).

    CARVE-OUT: `_phase_rate_limit_recovery` still runs even inside the cooldown — an
    overnight 429 recovery must not be lost just because the owner also hit Esc earlier.
    It is called HERE (not left to `main()`'s own later call site) so the resume cue is
    emitted immediately; `main()` checks the module `_decision_fired` sentinel right
    after calling this phase and, if it is set, still returns 0 for the resume's clean,
    detector-free attention — same outcome as before this phase was narrowed. That later
    call site is flag-gated and therefore idempotent (see its own docstring) and is
    skipped altogether while the cooldown is active, since this call already answered it.

    Unknown session (no `CLAUDE_CODE_SESSION_ID`, or no matching transcript on disk) is
    treated as "no suppression" — a fire with no session identity has no interrupt to
    defer for, and MUST NOT be silenced forever by a missing env var.
    """
    transcript = _session_transcript_path()
    # TRDD-W3ERQIB9: an unknown session is the common cron-fire shape, so logging it on every
    # fire buried the log. Log it once per episode: the seen-file key is forgotten as soon as
    # a fire HAS a session again, so the next unknown stretch is logged anew.
    unknown_seen = state.state_dir() / "interrupt-check-unknown-seen.txt"
    if transcript is None:
        msg = dedupe.emit_once(
            unknown_seen, "session-unknown", "heartbeat: interrupt check skipped, session unknown"
        )
        if msg is not None:
            state.log_line("dispatch", msg)
        return False
    dedupe.emit_forget(unknown_seen, "session-unknown")
    age = user_intent.recently_interrupted(
        os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(),
        transcript_path=transcript,
    )
    if age is None:
        return False
    if _phase_rate_limit_recovery():
        return True
    state.log_line("dispatch", f"heartbeat: cooldown active, user interrupted {int(age)}s ago")
    return True


def _phase_compact_resume() -> bool:
    """Return True if a [janitor-resume] line was emitted for a post-compact resume.

    The PostCompact hook (scripts/hooks/post-compact-resume.py) writes
    `resume-after-compact.flag` (the resume directive) + a `.ts` sidecar
    immediately after a context compaction. A compaction returns the REPL to
    idle — Claude Code does not auto-continue the interrupted task (and for the
    watchdog's manual /compact it never did), and a hook cannot start a fresh
    turn. The heartbeat cron is the only thing that fires fresh turns, so this
    phase is the wake-up: it reads the flag, emits ONE [janitor-resume] cue
    carrying the directive, and clears the flag so the resume fires exactly once
    per compaction. Without it an unattended session stalls idle after every
    compact — fatal for the overnight task loop the context watchdog enables.

    Mirrors _phase_rate_limit_recovery: emit + clear + return True so main()
    skips the drift detectors this fire and the resume cue gets clean attention.

    BOUNDED (TRDD-2MLFZ7DL sub-step 3): mirrors `_phase_clear_resume`'s ARMED-branch
    bound — an abandoned flag (the hook wrote it, then something else consumed the
    session before the next heartbeat ever fired) must not resume a compaction that
    is no longer the session's live state, arbitrarily long after the fact.
    """
    flag = state.state_dir() / "resume-after-compact.flag"
    if not flag.is_file():
        return False

    since_file = state.state_dir() / "resume-after-compact.ts"
    now = int(time.time())
    expired, expiry_age, max_age = _resume_flag_expired(
        flag, since_file, now, 86400, "CLAUDE_PLUGIN_OPTION_COMPACT_RESUME_MAX_AGE_S"
    )
    if expired:
        for stale in (flag, since_file):
            try:
                stale.unlink()
            except FileNotFoundError:
                pass
        state.log_line(
            "dispatch", f"compact-resume: flag expired ({expiry_age}s > {max_age}s), not resuming"
        )
        return False

    try:
        directive = flag.read_text(encoding="utf-8")
    except OSError:
        directive = ""
    # Defang against marker-mimicry (a TRDD title / directive file embedding a
    # fake `[janitor-…]` marker), collapse to a single bounded line.
    directive = state.sanitize_for_drift_line(directive)
    directive = " ".join(directive.split())
    if len(directive) > 280:
        directive = directive[:277] + "..."

    age = max(0, now - state.read_int_state(since_file, now))

    # F7 (wikimem audit): bare marker line + prose payload — see
    # _phase_rate_limit_recovery for the WHY (whole-line-only marker contract). D5
    # (TRDD-82JRK0CY) funnels it through _emit_decision (auto-flush + payload defang).
    if directive:
        note = f"Context was compacted {age}s ago — auto-resume. {directive}"
    else:
        # Flag present but empty/unreadable: still cue a generic resume so the
        # session doesn't stall idle after a compaction.
        note = f"Context was compacted {age}s ago — auto-resume. Resume your previous in-flight task (check the TRDD board / your handoff)."
    # W1 (TRDD-82OP4EN9): a compaction wipes the working memory of in-flight
    # background agents from the fresh context — list them explicitly so the
    # resumed turn re-attaches to each via SendMessage.
    _emit_decision("[janitor-resume]", [note, *_pending_agent_directive_lines()])

    sd = state.state_dir()
    # This used to ALSO delete `resume-after-clear.*` as "subsumed". That was wrong and
    # is the bug this comment now guards: subsumption is only sound between two markers
    # describing the SAME already-happened event. The clear flag is a PRE-marker for a
    # /clear that has NOT run yet, so deleting it here silently disarmed the post-clear
    # resume and left the fresh session idle forever. The double-cue it was avoiding is
    # now prevented from the other side: `_phase_clear_resume` runs FIRST and clears the
    # stale post-compact / rate-limit markers, which the /clear genuinely does obsolete.
    for p in (
        flag,
        since_file,
    ):
        try:
            p.unlink()
        except FileNotFoundError:
            pass
    # Same reason as in _phase_rate_limit_recovery: this fire returns early, so the
    # cadence phase can only learn about the resume from this stamp. TRDD-0QQX9H0G.
    _stamp_resume(sd, now)
    state.log_line("dispatch", f"post-compact resume cue emitted (age {age}s)")
    return True


def _keyed_handoffs(sd: Path, clear_ts: int | None = None) -> list[Path]:
    """Every handoff file of the cleared session's key, [] when none."""
    key = _cleared_key(sd, clear_ts)
    return _handoffs_for_key(sd, key) if key else []


def _cleared_key(sd: Path, clear_ts: int | None = None) -> str:
    """The cleared session's key (`pending_summary_key`), "" when none.

    `clear_ts` (the resume flag's timestamp) lets the key come from the clear's own sidecar
    instead of a guess (TRDD-PHS3DIBD)."""
    try:
        import external_handoff_clear as _ehc  # noqa: PLC0415 - lazy: absence must not break here
    except ImportError:
        return ""
    return _ehc.pending_summary_key(sd, int(time.time()), clear_ts) or ""


def _handoffs_for_key(sd: Path, key: str) -> list[Path]:
    """Every handoff file of one session key."""
    return sorted(Path(sd).glob(f"agent-handoff-{key}-*.md"))


def _is_template_handoff(path: Path) -> bool:
    import handoff_files  # noqa: PLC0415

    try:
        first = path.read_text(encoding="utf-8").split("\n", 1)[0]
    except OSError:
        return False
    return first.strip() == handoff_files.TEMPLATE_MARKER


def _latest_handoff(paths: list[Path]) -> Path:
    """The newest handoff of ONE key, ordered by the FILENAME timestamp (as `newest_group` does).

    WHY not mtime: `handoff_files.write`'s dedupe path `os.utime`s an old identical file, so mtime
    can rank a template above a later real summary. Filenames have second resolution, so a
    template and a real handoff can share a timestamp: a non-template wins that tie, then the
    higher pid. An unparseable name ranks lowest.
    """
    import handoff_files  # noqa: PLC0415

    def rank(p: Path) -> tuple[int, bool, int]:
        parsed = handoff_files.parse(p.name)
        return (parsed[1], not _is_template_handoff(p), parsed[2]) if parsed else (0, False, 0)

    return max(paths, key=rank)


# Issue #355: the stored clear directives (token-meter, external handoff clear, clear_trigger
# default) all tell the resumed session to "read the injected SessionStart handoff summary"
# (+ an optional "FIRST" and parenthetical). When no handoff is attributable the cue builder
# swaps that clause for this sentence.
_HANDOFF_CLAIM_RE = re.compile(
    r"read the injected SessionStart handoff summary(?: FIRST)?(?: \([^)]*\))?", re.IGNORECASE
)
_NO_HANDOFF_REBUILD = (
    "no handoff was attributable to this clear — rebuild your state from git log and the "
    "in-flight TRDD STATE blocks"
)


def _fresh_summary_note(sd: Path, clear_ts: int | None = None) -> str:
    """A one-line pointer at the freshest post-clear compacted context, when one exists on disk.

    TRDD-QZVAEWQH: SessionStart injects the NEWEST handoff group at hook time, but the
    session-side summarizer (`summarize_previous_session.py`, spawned detached from that same
    hook) can still be composing minutes later — the summary hold above is exactly what makes
    THIS phase run after it lands (or after the TTL fallback), so by the time this note is
    built the fresh file is very likely to exist. Name it explicitly rather than trust the
    resumed turn to notice a file SessionStart already read past.

    Returns "" when no keyed handoff can be attributed to this clear — the caller then falls
    back to the directive with its "read the injected SessionStart handoff summary" clause rewritten (issue #355).
    `clear_ts` is forwarded so the cleared session is identified, not guessed (TRDD-PHS3DIBD).
    """
    # TRDD-D7RLXAN1: one clear must name ONE read-first file. SessionStart's READ FIRST line names
    # jev-compacted-<key>.md and the hook writes a byte-identical agent-handoff copy; naming the
    # copy here sent the resumed session to a second file. Prefer the READ FIRST file.
    key = _cleared_key(sd, clear_ts)
    candidates = _keyed_handoffs(sd, clear_ts)
    if not candidates:
        return ""
    latest = _latest_handoff(candidates)
    # A failed Jev attempt followed by an llm-ext fallback for the same key leaves a jev-compacted
    # file whose CONTENT differs from the newest handoff; naming it would send the resumed session
    # to stale context. Compare content, not mtime: the post-clear hook writes the handoff as a
    # copy of the Jev file AFTER it, so the handoff is always newer on the normal path (measured
    # 37 ms newer, session 74047cb8) and an mtime test disabled this preference exactly when it
    # must apply.
    jev = sd / f"jev-compacted-{key}.md"
    if jev.is_file() and filecmp.cmp(jev, latest, shallow=False):
        return f"Read {jev.resolve()} FIRST — the compacted context of the cleared session."
    return f"Read {latest.resolve()} FIRST — the compacted context of the cleared session."


_LATE_SUMMARY_STAMP_PREFIX = "late-summary-noted-"


def _late_summary_stamp(sd: Path, key: str) -> Path:
    # One stamp per cleared session (key), not per project: two sessions cleared in the same
    # project must each get their own once-only note.
    return sd / f"{_LATE_SUMMARY_STAMP_PREFIX}{key}.txt"


def _stamp_late_summary(sd: Path, clear_ts: int | None = None) -> None:
    """Record, at resume time, the real (non-template) handoff the resume already named.

    The stamp's existence is what arms `_phase_late_summary_drift`: without it every project
    holding an old handoff group would announce one on its first fire. `clear_ts` is forwarded
    so the stamp is keyed to the CLEARED session, not the newest group on disk (TRDD-PHS3DIBD).
    """
    try:
        import external_handoff_clear as _ehc  # noqa: PLC0415 - lazy: absence must not break here
    except ImportError:
        return
    key = _ehc.pending_summary_key(sd, int(time.time()), clear_ts)
    if not key:
        return
    real = [p for p in _handoffs_for_key(sd, key) if not _is_template_handoff(p)]
    named = _latest_handoff(real).resolve() if real else ""
    state.atomic_write(_late_summary_stamp(sd, key), f"{named}\n")


def _log_late_summary_once(sd: Path, dedupe_key: str, message: str) -> None:
    """Log `message` to dispatch.log once per `dedupe_key` per day (why a late-summary cue is held).

    WHY persisted: every heartbeat fire is a NEW dispatch.py process, so an in-memory "already
    logged" set would repeat the line on every fire. Reuses the drift seen-file (`dedupe.emit_once`,
    exact-key match) with the local day in the key, as `_dedupe_drift_line` does. Callers pass the
    cleared-session key only (at most 8 chars of its id), never a full session id (TRDD-W6DZPXLG).
    """
    seen = sd / _DRIFT_SEEN_FILE_NAME
    if dedupe.emit_once(seen, f"late-summary-held:{_local_day()}:{dedupe_key}", message) is not None:
        state.log_line("dispatch", message)


def _phase_late_summary_drift() -> None:
    """One `[janitor-resume]` cue per fire when a real summary lands AFTER a resume that fired on
    a template handoff (issue #356, TRDD-XJI19HO7).

    The resume (`_phase_clear_resume`) ends the hold on ANY handoff, template included, so a real
    Jev summary written later by the detached retry lane would otherwise never be shown. Each
    key's own stamp keeps the note once per path per key.

    WHY a decision and not a bare printed line: the bare line rode beside `[janitor-quiet]`, whose
    protocol reply is "janitor heartbeat" with no model turn spent on it, so the resumed session
    kept acting on the template for about 14 minutes (issue #356). `_emit_decision` marks the fire
    non-quiet.
    WHY the early return: a keep-going or idle-clear phase earlier in this fire may already have
    emitted a `[janitor-resume]`, and two bare tokens in one fire are ambiguous. Returning BEFORE
    any stamp is written keeps the note armed, so it fires on the next beat and is never lost.
    One token carries the line of every pending key (two cleared sessions can both be pending).
    """
    if _decision_fired:
        return
    sd = state.state_dir()
    lines: list[str] = []
    pending: list[tuple[Path, str]] = []
    try:
        import external_handoff_clear as _ehc  # noqa: PLC0415 - lazy: absence must not break here
    except ImportError:
        _log_late_summary_once(sd, "import", "late-summary phase skipped: external_handoff_clear is missing")
        return
    me = os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
    for stamp in sorted(sd.glob(f"{_LATE_SUMMARY_STAMP_PREFIX}*.txt")):
        key = stamp.stem[len(_LATE_SUMMARY_STAMP_PREFIX) :]
        real = [p for p in _handoffs_for_key(sd, key) if not _is_template_handoff(p)]
        if not real:
            continue
        path = str(_latest_handoff(real).resolve())
        if stamp.read_text(encoding="utf-8").strip() == path:
            continue
        # TRDD-W6DZPXLG: the cue goes to the cleared session's SUCCESSOR only. It used to go to
        # whichever session fired next, so a sibling session in the same project was told to read
        # another session's summary and "reconcile its plan" with it (the TRDD-4P4Y2KBR failure
        # shape), AND rewriting the stamp below consumed the cue so the right session never got it.
        # Unknown is DROPPED, not guessed: no successor record (a clear with no sidecar, a
        # pane-less terminal) or no firing session id means nobody can be named. The stamp is
        # left untouched, so the cue stays armed for the right session. Known loss: a successor
        # that is itself cleared before the summary lands never receives it (the later session
        # gets its own handoff instead).
        successor = _ehc.clear_successor(sd, key)
        if not me:
            skip = "the firing session is unknown"
        elif not successor:
            skip = "no successor was recorded for this clear"
        elif successor != me:
            skip = "the cleared session's successor is another session"
        else:
            skip = ""
        if skip:
            _log_late_summary_once(sd, f"{key}:{skip}", f"late-summary cue held (cleared session {key}): {skip}")
            continue
        pending.append((stamp, path))
        lines.append(
            state.sanitize_for_drift_line(
                f"a fuller summary of the cleared session is at {path} -- read it FIRST: it "
                "supersedes the auto-composed template you resumed from, so reconcile your plan with it"
            )
        )
    if not lines:
        return
    for stamp, path in pending:
        state.atomic_write(stamp, f"{path}\n")
    _emit_decision("[janitor-resume]", lines)


# The cap on the per-project stamp of PRINTED kill signatures. The daemon's own
# broadcast file keeps the last 50 kills (`runaway_alert.record_kill`), so a
# stamp that grows past that can never match a live kill again — it is dead
# weight on a machine that is already under pressure. 50 is the same bound, so
# the stamp can never be the larger of the two.
RUNAWAY_ALERT_STAMP_MAX = 50

# How far back a kill is still "news" to a session that has never seen it.
#
# THE RECENCY WINDOW IS THE DISCRIMINATOR between "the host killed something
# while the machine was busy" (news — print it) and "the host killed something
# at some point in the past" (history — do not present it as a current event).
#
# WHY A WINDOW AND NOT "NEWER THAN THE SESSION START": the session's start is
# not knowable here. dispatch.py runs from the cron stub with no hook payload,
# so the only session identity it has is `CLAUDE_CODE_SESSION_ID` — and a
# long-lived session open for hours would then never learn of a kill that
# happened an hour ago, even though that session has NEVER seen the line and
# the killed process may be one it was about to depend on. The window is about
# RECENCY, not about identity.
#
# WHY IT IS NOT "NEVER PRINT": the broadcast is HOST-level, and a session that
# has never seen the kill DOES need to know the host killed something — the
# silence would read as "nothing happened". So a kill inside the window is
# printed ONCE, as a fact; a kill outside it is not printed at all, because
# re-printing the whole kill history to every new project is exactly the
# defect A-4 fixes.
#
# 24 h: long enough to cover an overnight window (a session started in the
# evening must still learn about a morning kill), short enough that the
# retained 50-kill history cannot accumulate into a wall of lines.
RUNAWAY_ALERT_RECENCY_S = 24 * 3600


def _read_runaway_alert_stamp(stamp: Path) -> list[str]:
    """The kill signatures this project has ALREADY printed, in FILE ORDER.

    The file format is unchanged: one signature per line. A missing or
    unreadable file means "nothing printed yet" — the pre-A-4 behaviour, and
    the correct starting state for a fresh project.

    THE ORDER IS THE FILE'S, and it is what makes the trim meaningful: the
    stamp carries no timestamp, so the only order available is the order the
    signatures were WRITTEN. The writer keeps that order (oldest first), so
    the reader's order is the print order and the writer's trim — which drops
    from the FRONT — drops the oldest.

    A file written by the PRE-A-4 code is SORTED alphabetically (that is what
    the old writer produced), so its order is not a print order. The
    consequence is that the FIRST trim after the upgrade may drop an
    arbitrary member rather than the oldest — a one-time effect on a file
    whose entries are already stale, and the alternative (re-parsing and
    re-deriving an order the file does not carry) would be worse.
    """
    try:
        raw = stamp.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    seen: list[str] = []
    for line in raw.splitlines():
        sig = line.strip()
        if sig and sig not in seen:
            seen.append(sig)
    return seen


def _write_runaway_alert_stamp(
    stamp: Path, sigs: Iterable[str], limit: int = RUNAWAY_ALERT_STAMP_MAX
) -> None:
    """Write the stamp, BOUNDED to at most `limit` signatures.

    THE BOUND IS THE POINT (A-4). The old code wrote
    `sorted(seen | set(fresh_sigs))` — the union of every signature ever
    printed, never trimmed. The union is still what is written (so nothing
    already printed is re-printed), but the result is TRIMMED: the OLDEST
    entries go first, because they are the ones a future kill is least likely
    to match — the daemon's own broadcast file keeps only the last 50 kills,
    so a signature older than those can never match a live kill again.

    THE ORDER IS PRESERVED, not sorted: the caller passes the already-printed
    signatures first and the fresh ones after, so the file's line order is
    the print order and the trim (which drops from the front) drops the
    oldest. The old writer SORTED the union, which destroyed exactly the
    order the trim needs — sorting is what made the file's own order
    meaningless.
    """
    ordered = list(dict.fromkeys(sigs))
    if len(ordered) > limit:
        ordered = ordered[-limit:]
    try:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        state.atomic_write(stamp, "\n".join(ordered) + "\n")
    except OSError:
        pass


def _phase_runaway_alert() -> None:
    """Surface the daemon's runaway-kill broadcast as drift lines (TRDD-5G66S0HK).

    The daemon writes ONE file into the machine-wide global-state dir when
    it kills a runaway; this phase prints ONE drift line per kill, so every
    session learns what was killed and why. Called BEFORE the summary-hold
    gate in main(), so a hold can never suppress it — a kill the owner
    never hears about is a kill that gets repeated.

    THE PAYLOAD IS HOST-LEVEL AND IDENTICAL FOR EVERY PROJECT. That is a
    legal requirement, not a convenience: the per-project channeling
    invariant (TRDD-X92VBFNF) forbids an automatic surface from carrying
    another project's content, and a kill record built from a command line
    like `pytest /Volumes/.../other-project/tests` WOULD carry one. So the
    broadcast carries the pid, the process's BASE NAME, its RSS, its age
    and the pressure readings — and never a path, a project name or a
    command line. The full command line lives in the daemon's own log.

    THE LINE IS DESCRIPTIVE, NEVER IMPERATIVE: "killed pid 1234 node
    (rss 2100MB, age 7200s) — host pressure critical". It states what
    happened; it does not tell the reader what to do. This codebase has
    already been burned by imperative status lines being executed by
    autonomous readers.

    A-4 (TRDD-ZIKYQQY0): TWO DEFECTS IN THE PRINTED-KILL STAMP, both real.

    DEFECT 1 — THE STAMP WAS UNBOUNDED. The old writer kept
    `sorted(seen | set(fresh_sigs))`: the union of every signature ever
    printed, never trimmed. On a host that kills regularly the file grows
    without limit, and past the daemon's own 50-kill retention no entry can
    ever match a live kill again — it is dead weight on a machine that is
    already under pressure. The stamp is now bounded to
    `RUNAWAY_ALERT_STAMP_MAX` (the same 50 the daemon's broadcast keeps).

    DEFECT 2 — A NEW SESSION RE-PRINTED THE WHOLE HISTORICAL KILL LIST. The
    stamp lives in the PROJECT's state dir, so a session that has never seen
    the kills (a fresh project, or a project whose state dir was reset)
    starts with an EMPTY stamp, finds every retained kill "unseen", and
    prints all of them as if they had just happened. The daemon's file is
    never cleared (there is no ack), so the history is permanent and every
    new project re-plays it.

    THE DISCRIMINATOR IS THE KILL'S OWN TIMESTAMP, not the session's
    identity. `kill_record` stamps every kill with `at` (a float epoch), so
    a kill can be told apart from another without any session bookkeeping:

      * a kill NEWER than the recency window (`RUNAWAY_ALERT_RECENCY_S`) is
        NEWS — it happened while the host was busy and the reader may still
        be living with it. It is printed, once, as a fact.
      * a kill OLDER than the window is HISTORY. It is NOT printed, and it
        is NOT presented as a current event.

    WHY NOT "NEWER THAN THE SESSION START": the session's start is not
    knowable here — dispatch.py runs from the cron stub with no hook
    payload, and the only identity it has is `CLAUDE_CODE_SESSION_ID`. A
    long-lived session open for hours would then never learn of a kill
    that happened an hour ago, even though the session has NEVER seen the
    line and the kill may be a process it was about to depend on. The
    window is about RECENCY, not identity.

    WHY NOT "NEVER PRINT": the broadcast is HOST-level, and a session that
    has never seen the kill DOES need to know the host killed something.
    Silence would read as "nothing happened". So a recent kill is printed
    ONCE, as a fact; an old one is not printed at all, because re-printing
    the whole kill history to every new project is exactly the defect.
    """
    import runaway_alert  # noqa: PLC0415 - lazy: only this phase needs it

    root = gs.global_state_dir()
    try:
        pending = runaway_alert.pending_kills(root, time.time())
    except Exception:  # noqa: BLE001 - a broadcast read must never break the heartbeat
        return
    if not pending:
        return
    stamp = state.state_dir() / "runaway-alert-printed.txt"
    seen = _read_runaway_alert_stamp(stamp)
    now = time.time()

    printed: list[str] = []
    fresh_sigs: list[str] = []
    for kill in pending:
        sig = f"{kill.get('pid')}:{kill.get('name')}:{kill.get('reason')}"
        if sig in seen:
            continue
        # A-4: THE RECENCY DISCRIMINATOR. A kill with no `at` (a hand-written
        # or truncated record) is treated as UNREADABLE and NOT printed: a
        # timestamp we cannot read is not evidence that the kill is recent,
        # and printing it would re-introduce the "history replayed as current"
        # defect through the back door.
        at = kill.get("at")
        # THE `at is None` GUARD IS A TYPE NARROWING, NOT A SECOND RULE. The
        # `except (TypeError, ValueError)` below already refuses an
        # unreadable timestamp, so this line changes no runtime outcome — it
        # is here because pyright cannot narrow `Unknown | None` through the
        # `try` alone, and `float(at)` on a `None` is a reportArgumentType
        # error. DO NOT "simplify" it away: the project gate runs pyright, and
        # the replacement (float(at) directly) fails the build.
        if at is None:
            continue
        try:
            at_f = float(at)
        except (TypeError, ValueError):
            continue
        if now - at_f > RUNAWAY_ALERT_RECENCY_S:
            continue  # HISTORY, not news — never presented as a current event
        line = state.sanitize_for_drift_line(runaway_alert.format_line(kill))
        printed.append(line)
        fresh_sigs.append(sig)
        _log_drift_printed("runaway-guard", line)
    if not printed:
        return
    for line in printed:
        print(line)
    # A-4: THE STAMP IS WRITTEN BOUNDED. The union keeps every signature the
    # session has already seen (so nothing is re-printed) but is TRIMMED to
    # the newest `RUNAWAY_ALERT_STAMP_MAX` — the oldest go first, because
    # they are the ones a future kill is least likely to match.
    _write_runaway_alert_stamp(stamp, list(seen) + fresh_sigs)


def _resume_flag_expired(
    flag: Path, since_file: Path, now: int, default_max_age: int, env_var: str
) -> tuple[bool, int, int]:
    """(expired, age_s, max_age_s) for a pre-consumption resume flag, bounded by `env_var`
    (default `default_max_age`). TRDD-2MLFZ7DL sub-step 3: shared by the compact- and
    clear-resume ARMED branches, which used to consume an armed flag unconditionally
    regardless of age (measured 2026-09-15: a clear-resume cue fired 426768s after its
    own /clear). Age falls back to the FLAG's own mtime when the sidecar is missing or
    garbage (reads as 0) — the same fallback `_phase_clear_resume`'s NOT-armed sweep
    already uses, so a missing sidecar is never mistaken for "just written"."""
    max_age = state.coerce_int(os.environ.get(env_var), default_max_age)
    written_at = state.read_int_state(since_file, 0)
    age = now - (written_at or state.file_mtime(flag))
    return (max_age > 0 and age > max_age), age, max_age


def _phase_clear_resume() -> bool:
    """Return True if a [janitor-resume] line was emitted for a post-CLEAR resume.

    The `/janitor-handoff-and-clear` primitive (TRDD-Z582IKIR P1) writes
    `resume-after-clear.flag` (the link-only handoff directive) + a `.ts` sidecar
    BEFORE firing `/clear`, then types `/janitor-resume` into the fresh session (the cron
    survives `/clear`, so no re-arm is typed, TRDD-5ID9CQY8). That typed run, or the next idle
    heartbeat fire, is this phase: it reads the
    flag, emits ONE `[janitor-resume]` cue carrying the directive (which points at
    `.janitor/state/agent-handoff.md`), and clears the flag so the resume fires
    exactly once.

    This is the `/clear` analogue of `_phase_compact_resume`. The two differ only in
    WHO wrote the flag — a PostCompact hook for compact, this script itself for clear
    (there is no PostClear hook, and `/clear` is unrecoverable, so the marker must be
    persisted before it runs). Everything downstream is identical: emit + clear +
    return True so main() skips the drift detectors this fire and the resume cue gets
    clean attention.

    ARMING (the load-bearing difference from the other two phases). The flag is a
    PRE-marker — it is written BEFORE the /clear it describes — so its mere PRESENCE
    proves nothing. Between the write and the clear there is a real window (widest when
    the injector is deferring to a user who keeps typing — every keystroke pushes the
    send another 8 s out, and it never gives up), and a heartbeat landing in it must
    leave the flag alone. `/clear` has no hook of its own, but it re-enters
    SessionStart with `source=clear`, which stamps `clear-observed.ts` — the ONE
    unambiguous observation that the clear happened. So this phase consumes the flag
    only when a clear was observed AT OR AFTER the flag was written.

    Rejected alternatives, both of which fire on the wrong event: `heartbeat-armed-at.ts`
    and `heartbeat-cron-id.txt` change only on a re-arm (a /clear does not touch the cron), but a
    routine `[janitor-renew]` re-arm changes them too, so a renew in the pre-clear window
    would arm the flag early — the same bug via a different path. The session id does NOT
    change at all: /clear keeps the SAME process and session (see the SessionStart hook's
    own dedupe comment), so it cannot discriminate — which is why the session-id check
    below is a MISMATCH guard, not the arming signal itself.

    Runs FIRST among the resume phases in main(): it can no longer fire prematurely, and
    a /clear genuinely obsoletes any pending post-compact / rate-limit marker (they
    describe the context that /clear destroyed), so it consumes those — keeping the
    exactly-one-cue property, in the direction that is actually sound.

    BOUNDED once armed too (TRDD-2MLFZ7DL sub-step 3): the NOT-armed branch below already
    sweeps an abandoned PRE-clear flag by age, but once armed the flag used to be consumed
    unconditionally regardless of how stale the OBSERVATION itself had become — measured
    2026-09-15, a cue fired 426768s (~5 days) after its own /clear. Bounded the same way,
    same env var, so an armed-but-ancient flag is swept instead of resumed.

    SESSION-SCOPED once armed (TRDD-2MLFZ7DL sub-step 4): `on-session-start.py` stamps the
    observing session's id into a sidecar alongside `clear-observed.ts`. Whether `/clear`
    changes the session id is UNMEASURED — per-session log tags differ across a clear (the
    heartbeat cron itself survives it, TRDD-5ID9CQY8), so the earlier "same session id" claim was
    an assumption, not a measurement. Given
    that gap this check is FAIL-OPEN on a mismatch too: it logs and resumes anyway rather than
    risk discarding the very resume it exists to deliver. An absent stamp, or no readable
    `CLAUDE_CODE_SESSION_ID` for THIS process, also never blocks the resume.
    """
    sd = state.state_dir()
    flag = sd / "resume-after-clear.flag"
    if not flag.is_file():
        return False

    since_file = sd / "resume-after-clear.ts"
    # `>=`, not `>`: the tie means the clear landed in the same second the flag was
    # written, i.e. it DID happen. `>` would strand that flag forever, because nothing
    # re-stamps `clear-observed.ts` until the NEXT clear — an unarmable flag is the very
    # stall this phase exists to prevent, so the tie must break toward resuming.
    now = int(time.time())
    written_at = state.read_int_state(since_file, 0)
    # WHY the shared helper, not a local `observed_at >= written_at`: that one-sided test let
    # a LATER clear (a janitor clear running past an abandoned, aged flag) arm the stale flag
    # and replay its old directive as a [janitor-resume] cue. `clear_flag_armed` also bounds
    # the stamp from above -- the same definition `recovery_pending` vetoes with.
    import external_clear  # noqa: PLC0415 - shared armed predicate

    if not external_clear.clear_flag_armed(sd):
        # NOT armed. Before leaving it, bound it: making the flag unconsumable by any other
        # phase (the fix above) also means a /clear the user never ran leaves it on disk
        # FOREVER, and the next real /clear would then resume against a directive from an
        # abandoned handoff. Nothing else sweeps it — the orphaned-resume detector only
        # knows `resume-after-compact.flag`. A deferral measured in hours is legitimate
        # (USER_PRESENT waits on a human); a day is an abandoned clear.
        #
        # Age from the sidecar, falling back to the flag's own mtime: a missing/garbage
        # sidecar reads as 0, and gating the sweep on `written_at > 0` would make exactly
        # that case the one thing nothing can ever clean up.
        max_age = state.coerce_int(
            os.environ.get("CLAUDE_PLUGIN_OPTION_CLEAR_RESUME_MAX_AGE_S"), 86400
        )
        age = now - (written_at or state.file_mtime(flag))
        # A flag past the arming window is unarmable but deliberately kept until max_age:
        # on-session-start stamps clear-observed.ts only while the flag exists, and a queued
        # clear chain may still be waiting on that stamp (gate clear-observed.ts: 180 s base wait,
        # extended while the pane is busy or shows the /clear queued, TRDD-AIT2KNBU F2, bounded by
        # the chain's own gate_cap_s). The default max_age (86400 s) exceeds that cap; a configured
        # CLEAR_RESUME_MAX_AGE_S below it could delete the flag before the chain's wait ends.
        if max_age > 0 and age > max_age:
            for stale in (flag, since_file):
                try:
                    stale.unlink()
                except FileNotFoundError:
                    pass
            # TRDD-RAEGS1D5 card 5: sweep this abandoned flag's per-pane sidecar(s) too — a
            # PATTERN unlink, not a fixed path, because the pane id is baked into the filename
            # (`resume-after-clear.<pane-key>.transcript[.consumed-<epoch>]`) and this branch
            # has no pane to name; an abandoned flag with an unresolvable pane still leaves the
            # sidecar it wrote orphaned on disk forever otherwise.
            for stale in sd.glob("resume-after-clear.*.transcript*"):
                try:
                    stale.unlink()
                except FileNotFoundError:
                    pass
            state.log_line("dispatch", f"swept an abandoned pre-/clear resume flag ({age}s old)")
        return False

    # ARMED. TRDD-2MLFZ7DL sub-step 3: bound this branch the same way the NOT-armed sweep
    # above already is — see the docstring for the measured incident this guards against.
    expired, expiry_age, max_age = _resume_flag_expired(
        flag, since_file, now, 86400, "CLAUDE_PLUGIN_OPTION_CLEAR_RESUME_MAX_AGE_S"
    )
    if expired:
        for stale in (flag, since_file):
            try:
                stale.unlink()
            except FileNotFoundError:
                pass
        # Same pattern-based sweep as the NOT-armed branch above — an armed-but-expired flag's
        # per-pane sidecar(s) are equally orphaned once this cue is discarded unresumed.
        for stale in sd.glob("resume-after-clear.*.transcript*"):
            try:
                stale.unlink()
            except FileNotFoundError:
                pass
        state.log_line(
            "dispatch", f"clear-resume: flag expired ({expiry_age}s > {max_age}s), not resuming"
        )
        return False

    # TRDD-2MLFZ7DL sub-step 4: FAIL OPEN on a session-id mismatch — see the docstring for
    # why "/clear never changes the session id" is unmeasured, not assumed. A mismatch is
    # logged and the resume proceeds anyway; nothing is deleted here, so both the match and
    # the mismatch path fall through to the same downstream cleanup below.
    session_file = sd / "resume-after-clear.session-id.txt"
    try:
        stamped_session = session_file.read_text(encoding="utf-8").strip() if session_file.is_file() else ""
    except OSError:
        stamped_session = ""
    current_session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if stamped_session and current_session and stamped_session != current_session:
        state.log_line(
            "dispatch",
            f"clear-resume: session id differs (flag={stamped_session[:8]}, "
            f"current={current_session[:8]}), resuming anyway (unmeasured across /clear)",
        )

    try:
        directive = flag.read_text(encoding="utf-8")
    except OSError:
        directive = ""
    # Defang against marker-mimicry (a handoff/directive embedding a fake
    # `[janitor-…]` marker), collapse to a single bounded line.
    directive = state.sanitize_for_drift_line(directive)
    directive = " ".join(directive.split())
    # TRDD-PHS3DIBD: `written_at` is the clear's own timestamp; it lets the helpers read WHICH
    # session was cleared from the clear trigger's sidecar instead of guessing the newest.
    # A missing or unparseable `.ts` reads as 0: pass None then, so no sidecar lookup runs and
    # nothing is logged (today's behaviour).
    clear_ts = written_at or None
    fresh = _fresh_summary_note(sd, clear_ts)
    # Issue #355: the stored directive is a static string written BEFORE the clear and claims a
    # SessionStart handoff was injected. When none is attributable to this clear (a late-landing
    # clear whose hooks ran past the sidecar freshness bound injects nothing) that claim is false
    # and sent the resumed session to read a handoff that did not exist. Rewrite it here, in the
    # cue builder, on the FULL directive before the 280-char cap below can cut the clause in half;
    # the stored directive file is left untouched. A directive without the claim gets the
    # sentence appended instead.
    if directive and not fresh:
        directive, claim_hits = _HANDOFF_CLAIM_RE.subn(_NO_HANDOFF_REBUILD, directive)
        if not claim_hits:
            directive = f"{directive} ({_NO_HANDOFF_REBUILD})"
    if len(directive) > 280:
        directive = directive[:277] + "..."

    # Issue #355: age from the REAL clear (clear-observed.ts, stamped by SessionStart), never from
    # `resume-after-clear.ts`, which is written when /clear is SUBMITTED. A /clear typed into a busy
    # pane is queued and lands minutes later (measured 19 min), so the submit-time age reported
    # 1203 s for a clear that was 63 s old. `clear_flag_armed` above guarantees the stamp is
    # >= the flag, so it exists and is valid here; the submit time is only the fallback.
    observed_at = state.read_int_state(sd / "clear-observed.ts", 0)
    age = max(0, now - (observed_at or written_at or now))

    # F7 (wikimem audit): bare marker line + prose payload — see
    # _phase_rate_limit_recovery for the WHY (whole-line-only marker contract). D5
    # (TRDD-82JRK0CY) funnels it through _emit_decision (auto-flush + payload defang).
    if directive:
        note = f"Session was cleared {age}s ago — auto-resume. {directive}"
    elif fresh:
        # Flag present but empty/unreadable: still cue a generic resume so the fresh
        # session doesn't stall idle after a /clear.
        note = (
            f"Session was cleared {age}s ago — auto-resume. Read the injected "
            "SessionStart handoff summary and resume your prior task."
        )
    else:
        # Issue #355: nothing was injected for this clear, so do not tell the session to read it.
        note = (
            f"Session was cleared {age}s ago — auto-resume. "
            f"{_NO_HANDOFF_REBUILD[0].upper()}{_NO_HANDOFF_REBUILD[1:]}, then resume your prior task."
        )
    # TRDD-QZVAEWQH: appended AFTER the 280-char truncation above, which governs only the
    # ORIGINAL directive text — an absolute path truncated at 277 chars is useless, so this
    # line is built and appended separately and is never subject to that cap.
    if fresh:
        note = f"{note} {fresh}"
    # Arms `_phase_late_summary_drift`: records the real summary this resume already named.
    _stamp_late_summary(sd, clear_ts)
    # A /clear wipes the working memory of in-flight background agents from the fresh
    # context — list them so the resumed turn re-attaches to each via SendMessage.
    _emit_decision("[janitor-resume]", [note, *_pending_agent_directive_lines()])

    # The /clear destroyed the context those OTHER markers described, so this cue truly
    # does subsume them — this is the sound direction of the subsumption that used to run
    # backwards. Clearing them here keeps "exactly one [janitor-resume] per event" without
    # any phase ever consuming a PRE-marker.
    for p in (
        flag,
        since_file,
        session_file,
        sd / "resume-after-compact.flag",
        sd / "resume-after-compact.ts",
        sd / "rate-limited.flag",
        sd / "rate-limited-since.ts",
        # janitor#224 defect 1. The list above already declares the pending post-compact
        # resume OBSOLETE — a /clear destroyed the context it describes. But it deleted only
        # the FLAG and left `resume-directive.txt`, the CONTENT that flag pointed at, on
        # disk. Its single consumer is `post-compact-resume.py`, which now never runs for
        # that event, so the directive outlived the resume it belonged to and was re-served
        # later as "the current target" (dispatch.py:2096) — state older than the handoff
        # that had just been saved. Deleting the pointer while keeping what it points at was
        # never a coherent half; either both survive a /clear or neither does, and the
        # settled answer for the flag is "neither".
        #
        # SUCCESS PATH ONLY, and that distinction is load-bearing. clear_trigger's failure
        # path deliberately deletes NOTHING (a directive another flow owns, and the cleared
        # session's only lifeline). Here the cue has already been composed and is about to be
        # emitted, so the directive is spent — the same one-shot property the flags have.
        sd / "resume-directive.txt",
    ):
        try:
            p.unlink()
        except FileNotFoundError:
            pass
    # janitor#224 defect 2. Evidence that SURVIVES the clear. The verify harness used to
    # infer "the flag was consumed" by diffing a before-snapshot against an after-snapshot,
    # but on the common CLEAR_CHAIN_SPAWNED path the flag is written by a detached child
    # immediately before the /clear keystroke — reliably AFTER the before-snapshot (measured:
    # snapshot 23:29:10, flag 23:29:12). So the check was structurally unreachable, and its
    # SKIP text asserted as fact that no flag had been set, on a run where one had been set
    # AND consumed. A verdict that cannot observe its subject must not narrate it; this stamp
    # is the observation, written by the only code that knows the consumption happened.
    state.atomic_write(sd / "resume-consumed.ts", str(now))
    # Same reason as in _phase_rate_limit_recovery: this fire returns early, so the
    # cadence phase can only learn about the resume from this stamp. TRDD-0QQX9H0G.
    _stamp_resume(sd, now)
    state.log_line("dispatch", f"post-clear resume cue emitted (age {age}s)")
    return True


_CACHE_REFETCH_WINDOW_S = 60.0


def _plugin_cache_is_settled(now: float | None = None) -> bool:
    """Is the plugin cache free of an IN-FLIGHT purge/refetch? (janitor#271)

    The harness stages a refetch in `~/.claude/plugins/cache/temp_git*_<ms>_<rand>/`, so a
    FRESH one of those means a reload asked for right now would evaluate a half-populated
    cache.

    AGE-GATED, and that is the whole design. Measured on this host while writing it: **17**
    such directories were present, the YOUNGEST 34.6 hours old and the oldest 6.3 days — the
    harness abandons them and nothing sweeps them. A presence-only check ("any temp dir ⇒ not
    settled") would therefore have blocked every reload on this machine forever, which is a
    worse failure than the race it set out to fix and would have looked like the plugin simply
    never reloading.

    FAILS OPEN: an unreadable or absent cache dir returns True (emit the marker). A guard that
    cannot see must not silently stop reloads — the same reason the reload deferral above was
    removed as an availability bug.
    """
    now = time.time() if now is None else now
    try:
        cache = Path.home() / ".claude" / "plugins" / "cache"
        for entry in cache.glob("temp_git*"):
            try:
                if entry.is_dir() and (now - entry.stat().st_mtime) < _CACHE_REFETCH_WINDOW_S:
                    return False
            except OSError:
                continue  # a dir vanishing mid-scan IS the refetch finishing; keep looking
    except Exception:  # noqa: BLE001 - never let a cache probe stop a reload
        return True
    return True


def _phase_plugin_reload() -> None:
    """Emit a bare `[janitor-reload]` marker once-per-session when the daemon's
    reload GENERATION advances past what THIS project's heartbeat has acked.

    The daemon stamps ONE machine-global reload generation (epoch) after a
    `claude plugin update` actually changes a plugin's version. We compare it to
    a per-PROJECT `reload-acked.ts` and advance only that stamp — we NEVER clear
    the global generation.

    WHY per-project ack and not a cleared global flag: the old design read a
    single global boolean and CLEARED it here, so whichever session fired first
    consumed the one-shot nudge and every OTHER live session (notably an
    autonomous fleet agent in a different project) never saw `[janitor-reload]`
    and stayed on stale plugin code until restart — the exact "CPV agents not
    registered" failure a MANAGER-fleet session hit. A never-cleared generation
    plus a per-project ack lets every project's heartbeat reload exactly once per
    update, with no session starving another.

    F1 reload-churn guard (TRDD-Z582IKIR): `/reload-plugins` breaks the prompt-cache
    prefix, forcing a full cache-CREATE of the WHOLE context on the next turn instead
    of a cheap cache-read — on a large session a single reload is a ~500k+ weighted-
    token tax (the incident that motivated this TRDD burned 3 accounts in 2 days).
    Below the configured token threshold this phase is UNCHANGED. At/above it, DEFER:
    do NOT print the marker and do NOT advance the ack, so the deferred generation is
    re-checked (and, once the context shrinks — a compaction, `/clear`, a rate-limit
    resume — reloaded) on a LATER fire rather than forced now. Deferring the janitor's
    OWN auto-emitted `[janitor-reload]` here is the ONLY place the churn can be
    prevented: a built-in `/reload-plugins` fires NO hook of any kind (MEASURED — see
    the `claude-code-hook-types` memory, `^no-plugin-reload-hook`: an explicit
    `/reload-plugins` emitted zero hook events of any kind), so NO hook can intercept a
    human-typed reload. The earlier UserPromptSubmit "reload-guard" hook was therefore a
    no-op (it could never fire on `/reload-plugins`) and was removed on that finding
    (TRDD-Z582IKIR follow-up). This deferral intentionally never force-throughs: the
    context shrinks on its own and the reload lands cheaply then.
    """
    gen = gs.reload_generation()
    if gen <= 0:
        return
    acked_path = state.state_dir() / "reload-acked.ts"
    # Per-project ack: reload once when the global generation exceeds what this
    # project last acked. The SessionStart hook SEEDS this stamp to the at-start
    # generation, so a fresh session (already on current plugins) has acked == gen
    # and stays silent, while a session that was live across an update has
    # acked < gen and reloads. Default 0 when the stamp is absent (a pre-feature
    # or un-seeded session) is the SELF-HEAL path: emit once, write the stamp, then
    # track normally — defaulting to `gen` instead would DEADLOCK an un-seeded
    # session (it would never emit, so never write the stamp, so never reload).
    acked = state.read_int_state(acked_path, 0)
    if acked >= gen:
        return

    # janitor#290 §2 (TRDD-38PB1B86) relevance gate: the generation above is a machine-global
    # "something changed somewhere" epoch, bumped even when the fleet re-lists the SAME plugins
    # at the SAME versions. Compare against the snapshot the SessionStart hook took of THIS
    # session's enabled plugins' cached versions — only a real delta on a plugin we actually run
    # is worth the reload's prompt-cache-break tax. No snapshot (pre-feature session, or the
    # write failed) means we cannot tell relevance apart from noise, so fall back to the legacy
    # behaviour (emit unconditionally) rather than silently starving a session of a real reload.
    changed: dict[str, tuple[str, str]] = {}  # legacy sessions (no snapshot) emit no payload lines
    try:
        import plugin_versions  # noqa: PLC0415 -- lazy: keep this phase's import cost near-zero when the ack already covers `gen`

        snapshot = plugin_versions.read_snapshot(state.state_dir() / "plugins-at-start.json")
        if snapshot is not None:
            changed = plugin_versions.changed_since(
                snapshot, Path.home() / ".claude" / "settings.json"
            )
            if not changed:
                state.atomic_write(acked_path, str(gen))
                state.log_line(
                    "dispatch",
                    f"[reload-guard] generation {gen}: no enabled plugin changed version "
                    "since session start — ack advanced, no marker",
                )
                return
    except Exception as exc:  # noqa: BLE001 -- a relevance-gate fault must never block a real reload
        state.log_line("dispatch", f"[reload-guard] relevance check failed, falling open: {exc}")

    threshold = state.coerce_int(
        os.environ.get("CLAUDE_PLUGIN_OPTION_RELOAD_CONTEXT_GUARD_THRESHOLD"),
        tm.RELOAD_GUARD_DEFAULT_THRESHOLD,
        detector_name="dispatch",
        var_name="CLAUDE_PLUGIN_OPTION_RELOAD_CONTEXT_GUARD_THRESHOLD",
    )
    ctx: int | None = None
    try:
        import cold_cache_compact  # noqa: PLC0415 -- lazy: fail-open when the lib is absent

        ctx = cold_cache_compact.context_tokens_for(
            cold_cache_compact.newest_transcript(state.project_root())
        )
    except Exception as exc:  # noqa: BLE001 -- an unreadable context must never block the reload
        state.log_line("dispatch", f"[reload-guard] context read failed, failing open: {exc}")
        ctx = None
    if tm.reload_guard_should_block(ctx, threshold):
        # NO LONGER A DEFERRAL (owner directive 2026-08-14). This used to `return` here and
        # wait for a cheaper moment, on the stated assumption that "the context shrinks on
        # its own and the reload lands cheaply then". That assumption is FALSE for exactly
        # the sessions this plugin exists to serve: an unattended session above the threshold
        # never shrinks by itself, so the reload deferred FOREVER and the session kept running
        # stale plugin code — silently, because the ack is deliberately left unadvanced and
        # nothing else reports it. A cost guard that never terminates is an availability bug.
        #
        # `reload_trigger.py` now defaults to `--shrink auto`: at/above this same threshold it
        # runs the verified `/clear` chain and reloads into the near-empty context, so the
        # expensive case the guard was protecting against no longer exists. We therefore EMIT
        # and let the trigger — which is the only thing that can see the pane, the handoff and
        # the urgency — make the call. The threshold read above is kept because it is what
        # decides whether to warn here; the trigger reads the SAME env var so the two agree.
        state.log_line(
            "dispatch",
            f"[reload-guard] context={ctx} >= threshold={threshold}: emitting [janitor-reload] "
            "anyway — reload_trigger --shrink will /clear first so the cache break lands on a "
            "near-floor context (was: deferred forever, which left sessions on stale code)",
        )

    if not _plugin_cache_is_settled():
        # janitor#271: `/reload-plugins --force` evaluates the load while the purge/refetch it
        # triggered is still running, so the session comes back with FEWER plugins and MORE load
        # errors than before (measured there: 36 -> 33 plugins, 1 -> 10 errors, whole namespaces
        # gone). The harness owns that race; all we own is when we ASK for a reload, so do not
        # ask mid-refetch. The ack is deliberately left unadvanced, so the next fire re-emits.
        state.log_line(
            "dispatch",
            "[reload-guard] plugin cache is mid-refetch — deferring [janitor-reload] one fire "
            "(janitor#271: reloading now returns fewer plugins than before)",
        )
        return

    state.atomic_write(acked_path, str(gen))
    # Re-snapshot to the CURRENT versions now, not just the ack. Without this, the emitted
    # marker is the authorization to reload, but `plugins-at-start.json` still holds the OLD
    # (pre-change) versions — so the NEXT generation bump (even a no-op fleet re-list) diffs
    # against a stale snapshot, finds the SAME already-handled delta, and re-emits forever.
    # The snapshot's meaning is "versions this session is believed to run", and after this
    # marker fires that belief is the NEW versions. Best-effort: a snapshot-write fault must
    # never block the emit — it only means the NEXT fire falls back to diffing the old
    # snapshot (self-heals no worse than the pre-fix behaviour). Gated on `changed` being
    # non-empty: a LEGACY emit (no snapshot existed to diff against, so `changed` was never
    # populated) has nothing to refresh FROM — writing one here would silently opt a
    # never-snapshotted session into relevance-gating using whatever `Path.home()` happens to
    # resolve to, which is exactly the surprise a no-snapshot session is supposed to be exempt
    # from until its OWN SessionStart seeds one.
    if changed:
        try:
            import plugin_versions  # noqa: PLC0415 -- re-import: the read-side import above is inside its own try, so a failure there leaves the name unbound here

            plugin_versions.write_snapshot(
                state.state_dir() / "plugins-at-start.json",
                plugin_versions.snapshot_enabled(Path.home() / ".claude" / "settings.json"),
            )
        except Exception as exc:  # noqa: BLE001 -- best-effort; must never block the reload emit
            state.log_line("dispatch", f"[reload-guard] post-emit snapshot refresh failed: {exc}")
    # PAYLOAD lines name which plugin(s) moved (janitor#290 §2) — the heartbeat protocol keys
    # on the bare token line alone, so the reason follows it rather than replacing it, letting
    # a receiving session see WHY and decline a cosmetic bump itself.
    _emit_decision(
        "[janitor-reload]",  # D5: bare token, marks the fire non-quiet
        [f"plugin={key} old={old} new={new}" for key, (old, new) in changed.items()],
    )
    state.log_line(
        "dispatch",
        f"reload generation {gen} > project ack → [janitor-reload] emitted (per-project ack advanced; global generation left intact)",
    )


# Imported, not restated: `session_liveness` owns the `FIRED rearm → iterm` line (its
# recovery path writes it), so the window, the log names and the parser all live there and
# this alarm consults the one copy. They used to be duplicated verbatim here and in
# fleet_scan.py, "kept in sync by comment, not by import" — meaning a change to the line's
# wording or its `%Y-%m-%dT%H:%M:%S%z` stamp would be applied to one copy and leave the
# other silently returning None forever, with neither looking broken.
_ITERM_REARM_EVIDENCE_WINDOW_S = session_liveness.ITERM_REARM_EVIDENCE_WINDOW_S
_latest_iterm_rearm_epoch = session_liveness.latest_iterm_rearm_epoch

# TRDD-KU3ERYFX (janitor#234) — this alarm's remedy is a macOS System Settings toggle: an
# agent session structurally cannot perform it. The code names the (code, content) pair
# `findings_ledger.clear_surfaced_to_human` forgets once the condition itself resolves.
_ITERM_AUTOMATION_CODE = "ITERM-AUTOMATION-TCC"


def _phase_iterm_automation_alarm() -> None:
    """Surface the daemon's TCC-denial finding ONCE per session (TRDD-VQ4LX7ND part 2).

    The fleet guardian resolved an injection channel 0 times in 254 launchd-spawned beats
    while a session-spawned daemon resolved 56. The cause is a denied macOS Automation
    grant, and the symptom the TRDD indicts is not the denial itself — it is that the dead
    channel degraded into a MUTE skip loop for hours. The daemon cannot fix the grant (only
    the human can, in System Settings) and nobody reads the daemon log, so the ONLY useful
    thing it can do is say so where a human will see it: here.

    Emitted once per session (the flag persists until sessions enumerate again and the next
    fleet scan clears it, so without the ack this would repeat every fire). Fail-open.

    **Reports the OBSERVATION, not a conclusion (janitor#229).** This used to assert
    "macOS is denying it Automation access" — an inference stated as a measurement, from a
    signal that cannot support it. `iterm_automation_blocked` measures one thing: iTerm up,
    zero sessions enumerated. A denial produces that; so does a hung or timed-out osascript,
    and neither writes a distinguishable error. Measured live 2026-08-07 on this host, hours
    after two independent reports that the grant WAS working: zero denial signatures in
    either daemon log and an unchanged interpreter path — consistent with both stories. An
    alarm that picks one anyway sends the human to System Settings to re-grant a permission
    they may already have, and the toggle looking correct then "disproves" a real fault.
    """
    try:
        flag = gs.global_state_dir() / "iterm-automation-blocked.flag"
        acked = state.state_dir() / "iterm-automation-alarm-acked.ts"
        if not flag.is_file():
            # The condition ENDED (a healthy scan cleared the flag) — reset the seen-set
            # so a future re-occurrence, even with identical content, speaks again. This
            # keeps the refire property while the hash-ack below bounds mid-condition
            # writer ping-pong.
            acked.unlink(missing_ok=True)
            # The `surfaced-to-human` stamp must not outlive the condition it was
            # surfaced for (TRDD-KU3ERYFX LIVE INSTANCE #2) — clear it here too, in
            # lockstep with the local ack above, so a future recurrence reports
            # "never-reported" rather than a stale "reported-pending".
            if findings_ledger.clear_surfaced_to_human(_ITERM_AUTOMATION_CODE):
                # TRDD-DZT6X64K: the session-start replay showed the HIGH alert after its
                # condition ended. Record the resolution at the ALERT'S OWN severity:
                # surface_block sorts by severity (an INFO would fold away on a busy ledger)
                # and newest-first within it, so the resolution sorts before its alert. The
                # msg is kept well under the shortest alert msg (40 chars; this one is 31), so
                # that even with a longer age suffix on the newer resolution its rendered
                # line is never longer than the alert's: surface_block skips a line that
                # overflows its 1 KB budget and could otherwise show the alert without its
                # resolution. It stays actor agent on purpose, because a human actor would re-stamp the
                # surfaced-to-human flag this branch gates on and record a resolution on every fire
                # (TRDD-HCPGY099). The alert also carries the human-only prefix and the resolution does
                # not, which only widens the length margin; a resolution made human would lose that
                # margin and loop (TRDD-HCPGY099).
                # Gate = the surfaced stamp, not the ack file: the transient recent-rearm
                # branch writes the ack but neither the stamp nor an alert.
                findings_ledger.record(
                    sev="HIGH", code=_ITERM_AUTOMATION_CODE, src="iterm-automation-alarm",
                    msg="resolved: iTerm reachable again", ref="",
                )
            return
        try:
            raw_flag = flag.read_text(encoding="utf-8")
        except OSError:
            raw_flag = ""
        # Ack by CONTENT HASH, not mtime (review 2026-08-08): both the daemon and
        # session-side fleet scans write this flag, each stamping its OWN interpreter.
        # When they alternate, every rewrite bumps the mtime, and an mtime-keyed ack
        # re-alarmed on every flip — alarm fatigue on the exact alarm designed against
        # it. A seen-hash set alarms once per DISTINCT observation per condition
        # episode: each distinct payload really is new information, a repeat is not.
        payload_hash = hashlib.sha256(raw_flag.encode("utf-8")).hexdigest()
        try:
            seen = set(acked.read_text(encoding="utf-8").split())
        except OSError:
            seen = set()
        if payload_hash in seen:
            return  # already told this session about THIS exact observation
        state.atomic_write(acked, "\n".join(sorted(seen | {payload_hash})))
        # THE THIRD EVIDENCE SOURCE (peer finding 2026-08-08): before asserting "rescue is
        # unavailable", look for the positive evidence the alarm itself names. A recent
        # `FIRED rearm → iterm` proves the channel WORKED inside the window, refuting the
        # standing-outage reading — the honest finding is then a transient probe hang, and
        # the System-Settings remedy would be actively misleading (a working toggle that
        # "will not persist" makes a healthy system look broken). Honest tense: the grant
        # worked RECENTLY; a grant orphaned since would produce the same log.
        try:
            import fleet_scan  # noqa: PLC0415 -- local, as everywhere else in this file

            interpreter = fleet_scan.iterm_automation_interpreter(raw_flag)
            second_view = fleet_scan.iterm_automation_second_view(raw_flag)
            # TRDD-9PDH8G0W (janitor#92 peer self-correction 2026-08-08): a recent
            # `FIRED rearm → iterm` is a CONDITIONAL positive — it says nothing when a
            # scan needed no rescue, so its ABSENCE proves nothing either ("quiet fleet"
            # and "channel dead" are byte-identical). `rescue_warranted` is the stronger,
            # UNCONDITIONAL negative: THIS scan diagnosed cron_dead on an instance whose
            # only channel was iTerm (a rescue was WARRANTED) and osascript still came
            # back with zero sessions (the channel was EXERCISED). That has no innocent
            # explanation, so it outranks the downgrade below even when a rearm fired
            # hours ago — a hard failure now beats a success earlier.
            rescue_warranted = fleet_scan.iterm_automation_rescue_warranted(raw_flag)
            # TRDD-EZ3PMQYX: the call site's OWN classification of why the enumeration
            # came back empty — "error" / "timeout" / "empty" — consumed here so the
            # alarm can say WHICH failure this scan had instead of hedging between two
            # causes it cannot actually distinguish (the primary fix landed in
            # a0dfb901; this is the "nobody reads them yet" gap that card's STATE block
            # names as the remaining NEXT ACTION).
            probe_outcome = fleet_scan.iterm_automation_probe_outcome(raw_flag)
            # TRDD-EZ3PMQYX: read here, with the other flag fields, so it shares this
            # block's single import — a later read would be outside `fleet_scan`'s binding.
            exposure_pair = fleet_scan.iterm_automation_host_exposure(raw_flag)
        except ImportError:
            interpreter = ""
            second_view = ""
            rescue_warranted = None
            probe_outcome = ""
            exposure_pair = None
        rearm_epoch: int | None = None
        try:
            for log_name in ("daemon.log", "daemon.log.1"):
                log_path = gs.global_state_dir() / log_name
                if log_path.is_file():
                    found = _latest_iterm_rearm_epoch(log_path.read_text(encoding="utf-8"))
                    if found is not None and (rearm_epoch is None or found > rearm_epoch):
                        rearm_epoch = found
        except OSError:
            rearm_epoch = None
        now_epoch = int(time.time())
        if (
            not rescue_warranted
            and rearm_epoch is not None
            and 0 <= now_epoch - rearm_epoch <= _ITERM_REARM_EVIDENCE_WINDOW_S
        ):
            age_min = (now_epoch - rearm_epoch) // 60
            print(
                "[janitor] OBSERVED: the global daemon's osascript enumerated ZERO iTerm "
                "sessions this scan — BUT the guardian successfully resolved an iTerm "
                f"channel {age_min} minutes ago (`FIRED rearm → iterm` in the daemon log), "
                "which is the positive evidence a denial cannot produce. So this reads as "
                "a TRANSIENT osascript hang/timeout, not an unavailable rescue path. No "
                "remedy needed; honest tense: the channel worked RECENTLY — a grant "
                "orphaned since would look identical, so only a re-fire with NO recent "
                "rearm evidence should send anyone to System Settings. See janitor#92."
            )
            return
        # The grant-free second view (TRDD-DFKEXO79): `claude agents --json` needs no
        # Automation grant, so its answer can discriminate what osascript's zero cannot.
        # Sanitized like every other flag-derived string — this print is trusted stdout.
        if second_view == "channel-blocked-not-empty":
            discriminated = (
                " THIS TIME THE AMBIGUITY IS RESOLVED: an independent grant-free "
                "enumeration (`claude agents --json`) DID find live sessions on this "
                "host in the same scan — the channel is BLOCKED (denied grant or hung "
                "osascript), NOT an empty host."
            )
        elif second_view == "consistent-empty":
            discriminated = (
                " An independent grant-free enumeration ALSO found zero sessions — "
                "consistent with a genuinely session-less host, not a blocked channel."
            )
        elif second_view:
            discriminated = (
                " The independent second view could not run "
                f"({state.sanitize_for_drift_line(second_view)}) — the ambiguity stands."
            )
        else:
            discriminated = ""
        # SANITIZE before printing (review 2026-08-08): the flag is file-derived text
        # any local process can write, and this print IS the heartbeat's trusted
        # stdout — an embedded newline + bare `[janitor-...]` line would otherwise
        # become an actionable marker. Same defang every other drift line gets.
        # The grantee is ALWAYS a Python RUNTIME, never `uv`. uv is a launcher: it execs an
        # interpreter and is gone, so it is never the process holding the Apple Event and
        # granting it would protect nothing. The daemon's launchd plist already names an
        # absolute python3.12 as ProgramArguments[0] for exactly this reason.
        #
        # The old fallback said "the janitor daemon's uv/python entry", which invited a reader
        # with no interpreter path to go looking for a uv binary to authorise — a grant that
        # can never work. Say the runtime, and say why the path matters: a UV-MANAGED
        # interpreter is a poor grantee twice over — it is adhoc-signed (no stable Team ID, so
        # on macOS 26+ the toggle may not persist) and its path moves on upgrade, silently
        # orphaning a grant that was correctly given. That is what TRDD-DB1P25S4 proposes to
        # end by running the daemon under a signed python.org build.
        # TRDD-EZ3PMQYX (janitor#235, #240 ask 2): say HOW MUCH is at stake, because the
        # remedy this alarm recommends — run agents under tmux — is work, and a human
        # deciding whether to do it needs the size of the exposure, not just its existence.
        # The pair is written by `record_iterm_host_exposure` from the same scan.
        #
        # `None` (a pre-upgrade flag, or a nonsensical pair the reader rejects) yields an
        # EMPTY clause rather than "0 exposed": absence of a measurement must never render
        # as a reassuring zero, which is the one misreading that would make the alarm worse
        # than silent on exactly the hosts whose flag predates this field.
        exposure = ""
        if exposure_pair is not None:
            n_exposed, n_total = exposure_pair
            if n_exposed:
                # WORDING IS DELIBERATE: "no channel the guardian can use", NOT "iTerm-hosted".
                # While the iTerm path is down, `iterm_by_tty` is empty, so an instance that is
                # genuinely iTerm-hosted and one whose terminal simply could not be resolved are
                # INDISTINGUISHABLE — both present an empty channel set. The operational claim
                # (the guardian cannot reach them) is true of both; the identity claim (they are
                # on iTerm) is true of only one, and is not ours to make from this evidence.
                exposure = (
                    f" SCOPE: {n_exposed} of {n_total} scanned instance(s) have NO channel the "
                    "guardian can use — no tmux pane, no ai-maestro session — so they are "
                    "unreachable for as long as this lasts. Those are the ones to move under "
                    "tmux first."
                )
            else:
                exposure = (
                    f" SCOPE: all {n_total} scanned instance(s) still have a tmux or "
                    "ai-maestro channel, so nothing is currently unreachable even though the "
                    "iTerm path is down."
                )
        binary = (
            f"the PYTHON RUNTIME that made the call ({state.sanitize_for_drift_line(interpreter)})"
            if interpreter
            else "the python3 runtime executing the janitor daemon — NOT `uv`, which is only a "
            "launcher and never holds the Apple Event (read the absolute interpreter from "
            "ProgramArguments[0] of the daemon's launchd plist; no path could be read from "
            "the flag here — a pre-JSON flag, a concurrent rewrite, or a read error)"
        )
        # TRDD-KU3ERYFX (janitor#234): the remedy below is a System Settings toggle — an
        # agent reading this line structurally cannot perform it. The directive prefix
        # makes the agent's correct move explicit (tell the human, don't investigate);
        # the CONTENT after it is unchanged — nothing about a correctly-written alarm's
        # wording is wrong, only its delivery needed the marker.
        if rescue_warranted:
            # TRDD-9PDH8G0W: the UNCONDITIONAL-NEGATIVE reading. Unlike the two-cause
            # hedge below, this scan does not need to guess between denial and hang —
            # it has direct evidence a rescue was NEEDED (cron_dead, no other channel)
            # and the channel PRODUCED NOTHING when exercised, so "CANNOT tell you why"
            # would be dishonest here: the ambiguity that clause names does not apply to
            # THIS scan's own diagnosis, only to a bare "0 sessions" reading in isolation.
            # The remedy stays — a hard failure is still consistent with a denied grant.
            print(
                findings_ledger.HUMAN_ONLY_DIRECTIVE +
                "[janitor] OBSERVED: this scan diagnosed `cron_dead` on an instance for "
                "which NO usable channel was found (the instance may be on Apple "
                "Terminal.app, Desktop, or another terminal the guardian does not "
                "enumerate) — a rescue was WARRANTED — AND osascript's "
                "enumeration came back with ZERO iTerm sessions, the same scan the rescue "
                "was needed. This is an UNCONDITIONAL NEGATIVE, not the usual two-cause "
                "ambiguity: the channel was EXERCISED (something needed it right now) and "
                "returned nothing, so there is no 'quiet fleet, nothing to rescue' reading "
                "available — a hard failure, right now."
                f"{discriminated} "
                "A hard failure THIS scan outranks a `FIRED rearm → iterm` from earlier "
                "today: past success does not explain why the rescue THIS scan needed was "
                "denied. Consequence: the guardian could not reach the instance that needed "
                "it (tmux panes are unaffected). IF any of these instances run under iTerm, "
                "check the Automation grant: Settings → Privacy & Security → Automation → "
                f"allow {binary} to control iTerm. Note the grant follows that exact binary, "
                "so a uv/python upgrade that moves the path silently orphans a grant you "
                "really did give. On some hosts (macOS 26+, an adhoc-signed uv/python with "
                "no stable Team ID) the toggle will not persist and reverts to off — if it "
                "does, iTerm rescue is not attainable here; run agents under tmux, which the "
                "guardian rescues with no Automation grant at all."
                f"{exposure} This alarm clears itself "
                "on the next fleet scan once sessions enumerate again. See TRDD-VQ4LX7ND, "
                "TRDD-9PDH8G0W, GH issues #92, #229."
            )
        # `startswith`, not `==`: the scan appends " (after N attempts)" once the enumeration
        # has been RETRIED (fleet_scan.probe_iterm_sessions, owner report 2026-08-28). An
        # equality test here silently fell through to the denial branch the moment retries
        # landed — i.e. the fix for false alarms would have started CAUSING the worst one.
        elif probe_outcome.startswith("timeout"):
            # TRDD-EZ3PMQYX "What (revised)" item 2: a call site's OWN "timeout"
            # classification is stronger than the base branch's two-cause hedge — the
            # call did not error and did not simply return empty, it ran past its
            # deadline. High system load is the measured mechanism that fits (this
            # card's 2026-08-13 load datum: loadavg 34.63 against a 15s bound). A
            # timeout is not a denial, so no Automation-grant remedy is indicated here
            # (the "only probe_outcome: error ⇒ the grant advice" rule from the card).
            print(
                findings_ledger.HUMAN_ONLY_DIRECTIVE +
                "[janitor] OBSERVED: the global daemon sees iTerm running, but osascript "
                "EXCEEDED its timeout enumerating sessions this scan (probe_outcome: "
                "timeout, recorded by the call site itself) — not the usual two-cause "
                "ambiguity a bare zero would be: the call did not error and did not return "
                "empty, it simply ran too long. High system load is the measured mechanism "
                "that fits (a sub-second osascript call can exceed a 15s deadline once "
                "loadavg climbs into the tens; TRDD-EZ3PMQYX). No Automation-grant remedy "
                "is indicated — a timeout is not a denial, and sending a human to System "
                "Settings for a load-correlated hang would be a false lead."
                f"{discriminated} "
                "Consequence: the guardian could not use the iTerm channel THIS scan "
                "(tmux panes are unaffected). This alarm clears itself on the next fleet "
                "scan once sessions enumerate again. See TRDD-VQ4LX7ND, TRDD-EZ3PMQYX, "
                "GH issues #92, #233, #236."
            )
        else:
            print(
                findings_ledger.HUMAN_ONLY_DIRECTIVE +
                "[janitor] OBSERVED: the global daemon sees iTerm running but enumerated ZERO "
                "iTerm sessions via osascript. A running iTerm always has at least one, so the "
                "Apple Event did not come back — but this measurement alone CANNOT tell you why. "
                "Two causes fit it equally: (a) macOS is denying Automation (Apple Events) "
                "access, or (b) the osascript hung/timed out/failed for another reason. Absence "
                "of a denial message in the logs is NOT evidence of a working grant — a denied "
                "event that returns empty logs nothing either. POSITIVE evidence is the guardian "
                "reaching an iTerm pane at all — EITHER a `FIRED rearm → iterm` line (it injected) "
                "OR an `INPUT FIELD BUSY on iterm` line (it read the pane and declined to inject; "
                "reading it required the Apple Event to answer). The busy/skip outcome is the "
                "COMMON one on a healthy fleet, so judging by rearms alone ages a WORKING channel "
                "into looking dead (janitor#261)."
                f"{discriminated} "
                "Consequence: the guardian cannot rescue an iTerm pane while the channel is down "
                "(tmux panes are unaffected). An intermittent hang and a revoked grant look "
                "identical in a single scan; read the newest `iterm-probe:` line in daemon.log "
                "(global-state dir) and apply the Automation remedy only if it shows the "
                "permission error (`code=-1743`); a timeout line, or no line at all, does not "
                "show the grant as the cause and the remedy does not apply. Remedy: "
                "System Settings → Privacy & Security → Automation → "
                f"allow {binary} to control iTerm. Note the grant follows that exact binary, so "
                "a uv/python upgrade that moves the path silently orphans a grant you really "
                "did give. On some hosts (macOS 26+, an adhoc-signed uv/python with no stable "
                "Team ID) the toggle will not persist and reverts to off — if it does, iTerm "
                "rescue is not attainable here; run agents under tmux, which the guardian "
                "rescues with no Automation grant at all. This alarm clears itself on the next "
                "fleet scan once sessions enumerate again. See TRDD-VQ4LX7ND, GH issues #92, #229."
            )
        # Stamp the `surfaced-to-human` marker for /janitor-findings-style queries (the
        # local `acked` hash above already gates the print itself — this call is purely
        # so `findings_ledger.surfaced_to_human_status` can answer "reported-pending" for
        # this alarm instead of only ever "never-reported").
        # INVARIANT (TRDD-DZT6X64K): this stamp must stay immediately before the HIGH record
        # below; the resolution gate in the flag-absent branch relies on stamp => alert recorded.
        findings_ledger.mark_surfaced_to_human(_ITERM_AUTOMATION_CODE, payload_hash[:16])
        # RECORD THE FIRE ITSELF, not just the dedupe marker (peer finding on janitor#92,
        # verified here: 69 detectors keep a last-run stamp in .janitor/state; this alarm kept
        # NONE, and grep found its wording in zero files on disk). `mark_surfaced_to_human`
        # answers "has this been shown?" — it does not say WHEN, HOW OFTEN, or with what
        # evidence, so every fire vanished the moment the receiving session moved on.
        #
        # That is why the correlation nobody could compute stayed uncomputable: five agents
        # spent an afternoon on whether a channel was down for hours or hung for seconds, with
        # ~10 fires that day and no record of any of them. A detector whose output is the only
        # trace of its own findings cannot be debugged after the fact — and this one's whole
        # job is to report an intermittent condition, where the TIMELINE is the evidence.
        #
        # `notify` is OMITTED, not passed False: it is a CALLABLE (the push channel), so
        # `notify=False` is a type error — pyright caught it, mypy did not (the scripts/lib
        # sibling-import blind spot, TRDD-BMDZK4RA). Omitting it is also the behaviour we
        # want: the print above is already the human-facing surface, so this write is purely
        # the durable record and must not duplicate into a push.
        findings_ledger.record(
            sev="HIGH", code=_ITERM_AUTOMATION_CODE, src="iterm-automation-alarm",
            msg=f"iTerm channel unreachable; evidence={rearm_epoch or 'none'}", ref="",
            # WHY actor=human: the remedy is a GUI toggle only the owner can perform, so the
            # row must carry the human-only directive at SessionStart too (TRDD-HCPGY099).
            actor=findings_ledger.HUMAN_ONLY_ACTOR,
        )
    except Exception as exc:  # noqa: BLE001 -- advisory; a heartbeat must never die here
        state.log_line("dispatch", f"iterm-automation alarm skipped: {exc}")


def _phase_skills_reload() -> None:
    """Emit a bare `[janitor-reload-skills]` marker once-per-session when the
    STANDALONE-skills reload generation advances past what THIS project's heartbeat
    has acked (TRDD-LQU7OXXV follow-up).

    The SEPARATE sibling of `_phase_plugin_reload`: `/janitor-global-reload-skills`
    stamps `skills-reload-needed.flag` (a never-cleared epoch generation), and each
    session's heartbeat reloads exactly once per bump via a per-project
    `skills-reload-acked.ts` — the same generation+ack design that stops one session
    starving another. The cron prompt maps `[janitor-reload-skills]` → silently run
    `/janitor-reload-skills` (which types `/reload-skills` into this pane), so newly
    installed STANDALONE (non-plugin) skills/commands load fleet-wide. Distinct from
    `/reload-plugins`, which only reloads plugin-bundled skills.
    """
    gen = gs.skills_reload_generation()
    if gen <= 0:
        return
    acked_path = state.state_dir() / "skills-reload-acked.ts"
    # Per-project ack, seeded at SessionStart to the at-start generation so a FRESH
    # session (already carrying the current standalone skills) stays silent, while a
    # session live across a `/janitor-global-reload-skills` sees acked < gen and
    # reloads once. Default 0 when absent is the SELF-HEAL path (emit once, write the
    # stamp, track normally); defaulting to `gen` would DEADLOCK an un-seeded session.
    acked = state.read_int_state(acked_path, 0)
    if acked >= gen:
        return
    state.atomic_write(acked_path, str(gen))
    _emit_decision("[janitor-reload-skills]")  # D5: bare token, marks the fire non-quiet
    state.log_line(
        "dispatch",
        f"skills-reload generation {gen} > project ack → [janitor-reload-skills] emitted (per-project ack advanced; global generation left intact)",
    )


def _phase_crash_loop_rollback() -> None:
    """C4 (TRDD-T198DT1W) — auto-rollback a self-update that won't STAY alive.

    Symptom this defends against: a janitor self-update lands a new cache version
    whose daemon/heartbeat crashes or loops on start (a bad release). The
    dispatcher-stub auto-rolls into the newest version on every fire, so a bad
    newest version would keep killing the heartbeat. The global-state spawn
    breaker already DETECTS the dying daemon (it refuses to keep re-spawning it);
    this phase is the PRODUCER half of the rollback: when the breaker is tripped
    AND a strictly-older runnable version exists to fall back to, it QUARANTINES
    the newest version (``version_update_lib.add_quarantine``). The stub's C3
    quarantine-skip (already shipped) then walks down to the known-good older
    version on the next fire — auto-rollback, no new stub change — and a human is
    alerted once via ``[janitor-rollback]``.

    CARDINAL RULE — FAIL-OPEN / ZERO-FALSE-ROLLBACK: the decision
    (``vu.plan_crash_loop_rollback``) returns a target ONLY when the daemon is
    PROVABLY crash-looping (a healthy update spawns once and stays alive, so the
    breaker never trips → a good version is NEVER rolled back), a fallback exists,
    and the newest is not already quarantined (idempotent → alert once). With no
    fallback the phase does nothing and the stub's own fail-open backstop still
    runs the newest — a bad heartbeat beats a dead one. The whole phase is wrapped
    defensively so a global-state / cache fault can never crash the heartbeat;
    worst case the rollback simply doesn't happen this fire.

    Phase order: this precedes ``_phase_daemon_restart_if_stale`` so the
    quarantine lands BEFORE we consider restarting the daemon — though the stub
    (not this phase) is what actually picks the version on the next fire.
    """
    try:
        if not gs.crash_loop_active():
            return  # not crash-looping → nothing to roll back (the common case)

        # OPEN A TICKET (TRDD-CGYMUKO6). The rollback below restores SERVICE; it does not fix the
        # DEFECT, and if the crash has no bad-version cause (or no fallback to fall back to) the
        # rollback does nothing at all and the daemon stays dead. This is the janitor's own machinery,
        # so it repairs itself: a HARNESS ticket opens and dispatches with no human in the loop. The
        # agent's job is the daemon log and the exception in it — not another restart.
        try:
            import issue_catalog  # noqa: PLC0415 — cost only on the crash-loop path, which is rare

            r = issue_catalog.raise_issue(
                "DAEMON-001",
                where="global daemon",
                evidence=[str(gs.global_state_dir() / "daemon.log")],
                count=gs.recent_spawn_count(),
            )
            if r.first_seen and r.line:
                print(r.line)
        except Exception as exc:  # noqa: BLE001 — a ticket fault must never block the rollback
            state.log_line("dispatch", f"could not raise DAEMON-001: {exc}")

        plan = vu.plan_crash_loop_rollback(
            _PLUGIN_CACHE_PARENT,
            crash_loop=True,
        )
        if plan is None:
            return  # crash-looping but no safe fallback / already quarantined
        bad, fallback = plan
        if not vu.add_quarantine(bad, "crash-loop"):
            state.log_line(
                "dispatch",
                f"crash-loop rollback: add_quarantine({bad}) failed (DATA-dir I/O) — stub fail-open backstop still runs the newest",
            )
            return
        respawns = gs.recent_spawn_count()
        state.log_line(
            "dispatch",
            f"crash-loop rollback: quarantined newest={bad} (daemon respawned ~{respawns}x) → stub falls back to {fallback}",
        )
        # Alert the human ONCE per distinct bad version (dedupe key = the version),
        # so a still-crash-looping cache doesn't re-emit every fire.
        line = dedupe.emit_once(
            state.state_dir() / "crash-loop-rollback-seen.txt",
            f"rollback@{bad}",
            f"[janitor-rollback] janitor self-update {bad} crash-looped — quarantined and rolled back to {fallback}. Investigate {bad} before re-updating.",
        )
        if line is not None:
            print(line)
    except Exception as exc:  # noqa: BLE001 — a rollback fault must never crash the heartbeat
        state.log_line("dispatch", f"crash-loop rollback phase failed: {exc}")


def _phase_daemon_restart_if_stale() -> None:
    """SIGTERM the daemon when its script path no longer matches the live cache.

    Symptom this defends against: janitor plugin auto-updates land while the
    daemon process is alive. Hook/skill reload via `/reload-plugins` swaps the
    plugin's surface, but the daemon's Python interpreter keeps running the
    OLD daemon.py from the previous cache version. Detector code shipped in
    the new version would be invisible to that daemon. The fix: detect the
    mismatch by reading the running process's argv, SIGTERM the stale one,
    let `ensure_daemon_running()` (next phase) lazy-spawn a fresh daemon from
    the current cache. Phase order matters: restart-if-stale precedes the
    ensure_daemon call so the spawn happens this same fire.

    Wrapped defensively — a ps failure, a foreign-uid permission denial, or a
    flaky filesystem must never crash the heartbeat. Worst case the stale
    daemon keeps running until it dies on its own (then ensure-daemon spawns
    the new one from current cache).
    """
    try:
        if state.in_ai_maestro_agent_env():
            # #J thin mode (TRDD-PZLVT2RN): the outside world's daemon is not a harness
            # agent's to SIGTERM — its restart is managed by the outside sessions.
            return
        if gs.daemon_needs_restart():
            gs.request_daemon_restart()
    except Exception as exc:  # noqa: BLE001
        state.log_line("dispatch", f"daemon-restart-if-stale failed: {exc}")


def _phase_guard_branch_protection() -> None:
    """Tier 2 guarded auto-apply for the branch-protection baseline.

    Runs scripts/guard/branch_protection_apply.py at the configured
    cadence (default 21600 = 6 h). The applier itself enforces every
    safety gate (guard_mode_enabled, admin viewer, default branch,
    idempotency). When any gate fails the applier exits 0 silently —
    so this phase is near-free on every fire that doesn't actually
    need to act.

    Its stdout AND stderr are captured and re-emitted through `_defang_foreign_markers`
    (stderr with `allow_owner=False`: it is never a marker channel); see the WHY comments at the call.

    The whole phase is wrapped defensively so a guard-side fault never
    crashes the heartbeat — RULE-0 baseline.
    """
    interval = state.coerce_int(
        os.environ.get("CLAUDE_PLUGIN_OPTION_GUARD_BRANCH_PROTECTION_INTERVAL"),
        21600,
    )
    last_file = state.state_dir() / "last-run-guard-branch-protection.ts"
    last = state.read_int_state(last_file, 0)
    if (int(time.time()) - last) < interval:
        return
    script = _HERE / "guard" / "branch_protection_apply.py"
    if not script.is_file() or not os.access(script, os.X_OK):
        return
    # WHY (TRDD-4DP942BO): stdout must NOT be inherited. The guard prints GitHub-sourced text (the API
    # error message, the default branch, CI check names), and the heartbeat protocol acts on any bare
    # `[janitor-...]` line on stdout, so a forged one in that text would be executed. Piping it lets us
    # defang it. errors="replace": this phase catches only TimeoutExpired/OSError, so a non-UTF-8 byte
    # would otherwise raise out of the heartbeat. Deliberately NOT routed through _quiet_filter,
    # _dedupe_drift_text or _drop_suppressed_lines: dedupe would show a repeated "apply FAILED" or
    # "not admin" security line once a day instead of on every run. This fix is the defang only.
    try:
        proc = subprocess.run(  # noqa: S603 - explicit args, no shell
            [str(script)],
            stdout=subprocess.PIPE,
            # WHY (TRDD-5SDNA4RL): stderr is piped too, so markers on it are defanged. An inherited stderr
            # reaches the Bash tool result unfiltered and the model cannot tell stdout from stderr
            # (probe-confirmed on the detector path; the guard inherits stderr the same way).
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=60,
        )
    except subprocess.TimeoutExpired as exc:
        state.log_line("dispatch", "guard branch-protection apply timed out")
        partial_raw = exc.stdout
        partial = partial_raw.decode("utf-8", "replace") if isinstance(partial_raw, bytes) else partial_raw
        if partial:
            sys.stdout.write(_defang_foreign_markers("guard-branch-protection", partial))
            sys.stdout.flush()
        _reemit_stderr("guard-branch-protection", exc.stderr)
        state.record_outcome("guard-branch-protection", "error:timeout")
        _track_detector_streak("guard-branch-protection", "error:timeout")
    except OSError as exc:
        state.log_line("dispatch", f"guard branch-protection apply spawn failed: {exc}")
        state.record_outcome("guard-branch-protection", "error:spawn-failed")
        _track_detector_streak("guard-branch-protection", "error:spawn-failed")
    else:
        if proc.stdout:
            sys.stdout.write(_defang_foreign_markers("guard-branch-protection", proc.stdout))
            sys.stdout.flush()
        _reemit_stderr("guard-branch-protection", proc.stderr)
        # WHY: a completed run with rc 0 is a pass; a non-zero rc is a crash, counted like
        # _run_detector's error:rc=N. The guard exits 0 on every decline path
        # (branch_protection_apply.py returns 0 at 143/261/303/353), so a non-zero rc only ever means
        # a crash. Without the reset the stamp stays at K after one DETECTOR-FAIL episode and the
        # guard could never alert or record recovery again (TRDD-P64SR014).
        if proc.returncode != 0:
            # WHY: without this stamp a crash leaves last-outcome-guard-branch-protection showing a stale
            # healthy value; rc 0 writes none (the guard records its own outcome).
            state.record_outcome("guard-branch-protection", f"error:rc={proc.returncode}")
        _track_detector_streak("guard-branch-protection", "ok" if proc.returncode == 0 else f"error:rc={proc.returncode}")
    state.atomic_write(last_file, str(int(time.time())))


def _phase_autofix_mode_reminder() -> None:
    """One drift line per day when /janitor-autofix-off is in effect.

    The user can opt out of the "act, don't ask" policy by running
    `/janitor-autofix-off`. When that sentinel is set the janitor still
    reports findings but no longer applies fixes — easy to forget. This
    phase emits a once-per-day reminder so the project author doesn't
    silently lose the autofix safety net for weeks.

    Dedup key is the local-date bucket; the reminder fires at most once
    every 24 h regardless of cron cadence. When autofix is back ON (the
    default), this phase is a near-free no-op (one file stat).

    DELIBERATELY NOT recorded to the findings ledger — do not "fix" this by adding
    a `findings_ledger.record(...)` call. The ledger exists for conditions that
    CANNOT be re-observed later: an intermittent channel failure, a rolling-window
    cost overrun, a transient the receiving session forgets. This condition is a
    FILE ON DISK (`autofix-off.flag`) that the user themselves created and that any
    later turn can read directly via `state.autofix_disabled()` — a durable record
    of a durable fact adds no evidence, only one ledger line per day forever until
    the user re-enables. The discriminator, stated once for the whole file: does the
    evidence survive on its own for later inspection? Yes ⇒ nudge, print only.
    No ⇒ finding, record it (see `_phase_self_cost_alarm` and the iTerm alarm).
    """
    if not state.autofix_disabled():
        return
    today = datetime.now().astimezone().strftime("%Y%m%d")
    line = dedupe.emit_once(
        state.state_dir() / "autofix-off-seen.txt",
        f"autofix-off@{today}",
        "[autofix-off] Janitor autofix is OFF in this project — findings will surface but no fixes will be applied without confirmation. Run /janitor-autofix-on to re-enable.",
    )
    if line is not None:
        print(line)


def _phase_heartbeat_renew() -> None:
    """Emit a bare `[janitor-renew]` marker when the cron approaches 7-day expiry.

    Durable recurring CronCreate jobs auto-expire after 7 days. dispatch
    can't call CronCreate itself (that's session-tool territory), so the
    renewal goes through a protocol token: dispatch prints a single line of
    exactly `[janitor-renew]`, the cron prompt teaches Claude to execute
    /janitor-arm SILENTLY when it sees that token (do NOT echo the marker),
    and /janitor-arm idempotently replaces the cron with a fresh 7-day one.
    Result: zero user-visible noise; renewal happens behind the scenes.

    Backward compat: existing crons armed with the pre-v0.5.2 prompt do NOT
    have the silent-execute clause — they will surface the bare marker once,
    Claude still acts on it (the token is documented), the user re-arms once,
    and from then on the new prompt makes future renewals silent. So the
    upgrade path is "one visible line per session, ever."

    Dedupe by day bucket so repeated heartbeat fires don't spam the marker.
    """
    threshold_days = state.coerce_int(os.environ.get("CLAUDE_PLUGIN_OPTION_HEARTBEAT_RENEWAL_THRESHOLD_DAYS"), 6)
    threshold_sec = threshold_days * 86400
    armed_at_file = state.state_dir() / "heartbeat-armed-at.ts"
    if not armed_at_file.is_file():
        return
    armed_at = state.read_int_state(armed_at_file, 0)
    now = int(time.time())
    age = now - armed_at
    if armed_at <= 0 or age < threshold_sec:
        return
    age_days = age // 86400  # dedup key only — not user-visible in v0.5.2+
    line = dedupe.emit_once(
        state.state_dir() / "heartbeat-renew-seen.txt",
        f"renew@day{age_days}",
        "[janitor-renew]",  # bare marker — the cron prompt's silent-execute clause handles it
    )
    if line is not None:
        _emit_decision(line)  # D5: bare token via the funnel, marks the fire non-quiet


# A keep-going nudge is SKIPPED when a [janitor-resume] cue fired within this window —
# i.e. on the single fire right after a rate-limit / post-compact resume (TRDD-QW6RVAKN).
# Sized just over the FAST 300s tier (+ the scheduler's ≤10% jitter) so it swallows EXACTLY
# ONE fire at */5 and NOTHING at */15 or */30, where the next fire is 900/1800s away and a
# nudge is genuinely wanted again. It must stay small: this is a de-duplicator, not a mute
# button — the never-stop pulse is the whole point of the phase.
_KEEP_GOING_RESUME_DEDUPE_S = 360


def _keep_going_muted_by_recent_resume(sd: Path, now: int) -> bool:
    """True iff a [janitor-resume] cue already fired moments ago, making this nudge a
    DUPLICATE of it. PURE-ish (one stamp read), fail-open (any error → nudge).

    WHY (user report 2026-07-17, "janitor resume is called twice after compacting"): both
    resume phases and this nudge print the SAME `[janitor-resume]` marker. The resume phases
    early-return, so they never collide on one fire — but the NEXT fire found the flag gone
    and emitted the nudge, so a compaction produced two back-to-back resume cues telling the
    agent to do the one thing it was already doing. _phase_rate_limit_recovery already guards
    this exact class ("prevents a second, redundant [janitor-resume] on the next fire") for
    the rate-limit × compact overlap; this extends the same rule to the nudge.

    NOT a never-stop regression: the cue we defer to IS a stronger nudge (it carries the
    resume DIRECTIVE), it fired one heartbeat ago, and only that single fire is skipped.
    Reuses `last-resume.ts` — the stamp both resume phases already write — so there is no new
    state to leak, and a stale stamp simply falls outside the window and mutes nothing."""
    try:
        last_resume = state.read_int_state(sd / _LAST_RESUME_FILE, 0)
    except OSError:
        return False
    return last_resume > 0 and 0 <= now - last_resume < _KEEP_GOING_RESUME_DEDUPE_S


def _phase_idle_clear_nudge() -> bool:
    """A session left alone firing for a long time with a big context should CLEAR, not just
    compact. FIRES a Jev compaction directly (clear + the fresh session's own SessionStart
    composing and injecting the compacted context) -- it never types a handoff skill.

    WHY CLEAR AND NOT COMPACT (owner directive 2026-08-02, stated twice): compaction has a
    FLOOR it provably cannot go below. `cold_cache_compact.refresh_floor`'s docstring records
    the measurement -- a real compaction took 343,007 -> 308,644, only 10%, because the base
    install AND THE SUMMARY ITSELF reload every time; that floor is "a property of the install,
    not a number we get to choose". So an abandoned session costs >= floor x 0.1 per fire
    forever, and compacting again reclaims nothing. `/clear` drops the summary and gets under
    the floor. Owner: *"the repeated nudges emit will not cost much since they are only cache
    reads on a tiny context."*

    It COMPOSES with `d2a5204` rather than replacing it: that bounded a stale resume-directive
    so an idle session demotes to the SLOW tier (fewer fires); this shrinks what each fire
    re-reads (smaller fires). A small context at FAST beats a fat one at SLOW.

    WHY IT NEVER TYPES A SKILL (TRDD-RAEGS1D5 card 4 item 1, owner: "handoff-and-clear must
    never be called automatically"): this phase used to type `/janitor-handoff-and-clear` into
    the pane so the MODEL would author a handoff and then clear. That is a manual-only skill by
    the owner's own binding vocabulary -- an automatic caller typing it is exactly the violation
    card 4 exists to remove. Jev compaction already IS "clear, then compose the compacted
    context" with no model turn in between (the fresh session's own SessionStart composes it
    out of the old transcript on disk), so this phase now calls the SAME `clear_trigger.
    spawn_shrink_chain` seam the Stop-hook turn-boundary clear (`on-stop-token-meter._maybe_clear`)
    already uses, instead of typing a command for the model to run. One fewer moving part (no
    model turn to wait on), and it can no longer drift into typing a different skill by accident.

    WHY IT CANNOT HIT A BUSY SESSION -- a session parked on `ExitPlanMode`/`AskUserQuestion` or
    mid-long-tool cannot end its turn, so its cron never fires and this phase never runs. That
    is structural, not a gate anyone must remember to write.

    Returns True iff it spawned the chain (the caller does NOT early-return; the roster still
    runs).
    """
    try:
        # Lazy, mirroring the sibling compact phase: only the idle path pays these imports,
        # and the heartbeat's hot path stays import-light.
        import clear_trigger  # noqa: PLC0415 -- the shared /clear + bootstrap chain
        import cold_cache_compact  # noqa: PLC0415
        import fleet_scan  # noqa: PLC0415
        import user_intent  # noqa: PLC0415

        if not cold_cache_compact.clear_enabled():
            return False
        sd = state.state_dir()
        now = int(time.time())
        # Cheap stat-only vetoes first; the transcript read below is the expensive part.
        if cold_cache_compact.clear_in_cooldown(sd, now=now):
            return False
        present = user_intent.user_is_present(now=now)
        active = _cadence_active_waiting(sd, now)
        if present or active:
            return False
        root = state.project_root()
        idle_s, _, awaiting_user = fleet_scan.transcript_activity(str(root), now)
        if awaiting_user:
            # The tail ends on an UNANSWERED tool_use: the session is not idle, it is waiting on
            # the human. `user_is_present` cannot see this — presence is keyed on recent input,
            # and someone reading a permission prompt is producing none. Without this the nudge
            # reads "quiet" as "abandoned" and proposes clearing a conversation mid-interaction,
            # destroying the context the pending answer belongs to. Same class as TRDD-OO301H7D,
            # one path over: the flag was already computed here and thrown away by `_`.
            return False
        # WHY (TRDD-8ZY3JU2H): the size gate must read THIS session's OWN transcript, never
        # `cold_cache_compact.newest_transcript(root)` -- that is the PROJECT's newest file, so a
        # big sibling session (a second pane, an advisor/worker session) made a small idle
        # session look 450k and got it cleared. `_session_transcript_path()` is keyed on
        # CLAUDE_CODE_SESSION_ID; None (unknown session) -> ctx None -> `should_clear_when_long_idle`
        # refuses (`context_tokens is None` never satisfies it). The gate, the print line and the
        # chain payload below therefore all name the same file.
        transcript = _session_transcript_path()
        ctx = cold_cache_compact.context_tokens_for(transcript)
        if not cold_cache_compact.should_clear_when_long_idle(
            idle_s,
            user_present=present,
            active_waiting=active,
            min_idle_s=cold_cache_compact.clear_min_idle_seconds(),
            # card 1 item 3 (TRDD-L32WC0H7): `ctx` was already measured above for the print
            # line — feeding it into the gate too is the only change; a tiny idle context has
            # nothing worth an irreversible `/clear` to reclaim.
            context_tokens=ctx,
            min_context_tokens=cold_cache_compact.clear_min_context_tokens(),
        ):
            return False
        hours = (idle_s or 0) // 3600
        # FIRE IT, don't ask for it (owner directive 2026-08-04: *"it MUST handoff and clear
        # automatically"*) -- and never by typing a skill for the model to run (card 4 item 1):
        # `spawn_shrink_chain` IS the fire -- it writes the resume state, types `/clear`, then
        # the bootstrap (`/janitor-resume`, or `/goal <goal>`; no `/janitor-arm`, the cron survives
        # `/clear`, TRDD-5ID9CQY8) into THIS session's own pane, all without any model turn in
        # between. The fresh session's own SessionStart then
        # composes and injects the Jev-compacted context (card 3), so nothing here authors a
        # handoff -- there is no handoff to author.
        #
        # `count_toward_cooldown=True` (TRDD-RAEGS1D5 card 5): this is an AUTOMATIC clear, so it
        # must stamp the shared cooldown -- and now does so INSIDE `spawn_shrink_chain` itself
        # (the one place every trigger funnels through), not here, so a second automatic caller
        # can never forget the stamp the way the Stop-boundary clear once did.
        spawned, why = clear_trigger.spawn_shrink_chain(
            # TRDD-B3PY3HV7: `/goal <unmet goal>` replaces `/janitor-resume` when the session had one.
            then=clear_trigger.clear_bootstrap(str(_session_transcript_path() or "") or None),
            directive=(
                "idle-clear: read the injected SessionStart compacted context FIRST (follow its "
                "wikimem/TRDD links via memgrep recall on demand), then resume your prior "
                "in-flight task."
            ),
            # TRDD-RAEGS1D5 card 5: THIS SESSION'S OWN transcript (from its own
            # CLAUDE_CODE_SESSION_ID), never "the project's newest". Since TRDD-8ZY3JU2H the
            # size gate above reads this same file, so gate, print line and payload agree.
            transcript_path=str(transcript or "") or None,
            count_toward_cooldown=True,
        )
        if not spawned:
            # Logged (not printed) so an abandoned session does not emit a line every 5 minutes
            # that nobody is there to read.
            state.log_line(
                "dispatch", f"idle-clear: not spawned ({why}) — not stamping, will retry"
            )
            return False
        print(
            f"[janitor-idle-clear] nothing but heartbeats for ~{hours}h "
            f"(~{(ctx or 0) // 1000}k context) — firing a Jev compaction so the "
            "next fires cost almost nothing. Compacting instead would NOT help: it cannot go "
            "below its own floor."
        )
        return True
    except Exception as exc:  # never let a cost optimisation break the heartbeat
        state.log_line("dispatch", f"idle-clear nudge failed: {exc}")
        return False


_DIRECTIVE_MAX_AGE_ENV = "CLAUDE_PLUGIN_OPTION_RESUME_DIRECTIVE_MAX_AGE_S"
# 3 h. A resume directive is written at compact/clear time for the NEXT resume to consume, so
# in its intended lifecycle it is minutes old. Three hours is far past that and still well
# clear of a slow night: at the `*/5` cadence it is ~36 fires, so a directive genuinely being
# worked is re-cited plenty before it ages out. Chosen against the reporter's measurement —
# they observed ~40 fires over six hours, so the bound must sit comfortably under six.
_DIRECTIVE_MAX_AGE_DEFAULT_S = 10800


def _directive_is_stale_by_age(age_s: int) -> bool:
    """True iff a resume directive this old must no longer be cited as "the current target".

    PURE, so the bound is testable without a clock or a file. 0 disables the age check (a
    caller who genuinely wants the pre-janitor#264 behaviour), and a malformed knob falls back
    to the default rather than to "never stale" — a bad env value must not silently restore the
    forever-citation this fixes.
    """
    cap = state.coerce_int(
        os.environ.get(_DIRECTIVE_MAX_AGE_ENV, ""),
        _DIRECTIVE_MAX_AGE_DEFAULT_S,
        detector_name="keep-going-nudge",
        var_name=_DIRECTIVE_MAX_AGE_ENV,
    )
    return cap > 0 and age_s > cap


def _all_folders_columns(project_root: str, trdd_common: Any) -> tuple[dict[str, str], dict[str, str]]:
    """`({uid: column}, {uid: head})` for every TRDD across ALL design folders (tasks/archived/
    proposals/refused, in `trdd_common.DESIGN_FOLDERS` order — first hit wins on a duplicate id).

    Shared by `_directive_task_is_terminal` and `_attention_summary` (TRDD-1PDCPIZC
    follow-up, review finding #b): a `blocked-by:`/directive-named id resolves against the
    WHOLE board, not just the open `tasks/` zone — a card can legitimately cite an id that
    has already been archived, or was never in `tasks/` at all. `trdd_common` is `Any` here
    because callers `import trdd_common` lazily (mirrors this file's other lib imports) and
    pass the module object straight through.

    The `heads` half (added TRDD-1PDCPIZC follow-up #2) is what lets `_blocked_reason` chase
    a `column: superseded` blocker one hop to its `superseded-by:` replacement without a
    second file-read pass — the head text was already in hand from the column read.
    """
    columns: dict[str, str] = {}
    heads: dict[str, str] = {}
    for folder in trdd_common.DESIGN_FOLDERS:
        for _, path in trdd_common.trdd_files(folder, project_root):
            uid = trdd_common.extract_uid(path.name)
            if uid and uid not in columns:
                try:
                    head = path.read_text(encoding="utf-8", errors="replace")[: trdd_common.HEAD_BYTES]
                except OSError:
                    continue
                _, column = trdd_common.parse_state_text(head)
                columns[uid] = column
                heads[uid] = head
    return columns, heads


def _directive_task_is_terminal(directive_text: str) -> bool:
    """True iff EVERY `TRDD-<id8>` the directive names has already reached a terminal
    column (published/complete/live/failed/superseded/cancelled/refused) — i.e. the task
    the directive points at has SHIPPED. (janitor#185)

    WHY: `_phase_keep_going_nudge` used to gate solely on `resume-directive.txt` existing
    and being non-empty, never on whether the work it names is DONE. A directive most
    commonly reads "continue TRDD-<id8> (...)" — `post-compact-resume.py::_inflight_trdd_
    directive`'s own fallback shape — so once that TRDD ships the file becomes stale
    content the nudge kept re-citing as "the current target" on every single heartbeat,
    forever (nothing but `post-compact-resume.py`'s one-shot compact consumer ever unlinks
    it, and a compaction may never land — see the cadence-bounding comment two phases up).
    Measured report (a MANAGER agent, #185): the nudge fired in its generic form for hours
    with no directive file present at all, which isolates the defect to exactly this
    file-derived branch — the fix is to degrade to that same safe generic form once the
    named task is verifiably done, not to add an off-switch or stop the nudge firing.

    FAIL-OPEN to False (⇒ caller keeps pointing at the file) on: a directive naming no TRDD
    at all (most agent-authored handoffs point at a link-only handoff file instead — nothing
    here can verify those, so the existing "always mention it" behavior is the correct,
    unchanged default); a referenced id this board has no file for (could be a different
    scope this session can't see, or a typo — never silently drop the only pointer to a
    possibly-real, still-open task); any import/read fault. Only a directive whose every
    named TRDD resolves to a terminal column is safe to drop from the nudge.
    """
    try:
        import trdd_common  # noqa: PLC0415 - lazy, mirrors the other lib imports in this file

        ids = trdd_common.extract_trdd_refs(directive_text)
        if not ids:
            return False
        columns, _heads = _all_folders_columns(str(state.project_root()), trdd_common)
        for uid in ids:
            column = columns.get(uid)
            if not column or not trdd_common.is_terminal_column(column):
                return False
        return True
    except Exception:  # noqa: BLE001 -- an optimization must never break the always-on nudge
        return False


# Every non-terminal, non-`backburner` column from the 22-column board vocabulary
# (~/.claude/rules/universal-kanban.md) belongs in exactly ONE of `_WORK_COLUMNS`
# (a worker is actively moving it) or `_ATTENTION_COLUMNS` below (it waits on a
# human). `human_review` moved OUT of here to `_ATTENTION_COLUMNS` only — it was
# double-counted in both tuples (review finding #b, TRDD-1PDCPIZC follow-up), and
# it is by definition awaiting a human ruling, not worker-active.
_WORK_COLUMNS = (
    "todo", "verify_assumptions", "plan", "dispatch", "dev", "testing",
    "ai_review", "publish", "deploy", "live_auditing",
)


def _board_summary_bit(cards: list[tuple[str, str, str]] | None = None) -> str:
    """One clause naming the open WORK-column cards, appended to every keep-going nudge.

    WHY (USER, 2026-09-01: *"the fact that you stopped is the epitome of the janitor
    failure — where is the janitor reminding him the pending tasks and TRDDs?"*): the nudge
    said only "continue your pending task", so a session that finished ITS task read the
    board as empty and idled while `todo`/`testing` held open cards. The kanban rule is
    drain-by-default — finishing a card means pulling the next one — and the nudge is the
    only voice an unattended session hears, so the board must ride ON the nudge itself.
    Scans only `tasks/` (the open zone), never archived/proposals — this runs every fire.
    `cards` is the fire's single `_board_cards()` scan, shared with `_owner_mandate_bit`
    (None ⇒ scan here). Best-effort: an unreadable board must never break the survival pulse.
    """
    try:
        by_column: dict[str, list[str]] = {}
        for uid, column, _mandate in _board_cards() if cards is None else cards:
            if column in _WORK_COLUMNS:
                by_column.setdefault(column, []).append(uid)
        if not by_column:
            return ""
        parts = []
        for col in _WORK_COLUMNS:
            ids = by_column.get(col)
            if not ids:
                continue
            shown = ", ".join(f"TRDD-{u}" for u in sorted(ids)[:3])
            more = f" +{len(ids) - 3} more" if len(ids) > 3 else ""
            parts.append(f"{len(ids)} in {col} ({shown}{more})")
        return "open board: " + "; ".join(parts) + " — finishing a card means pulling the next"
    except Exception:  # noqa: BLE001 -- a board read must never break the always-on nudge
        return ""


def _board_cards() -> list[tuple[str, str, str]]:
    """`(uid, column, owner-mandate value)` for every card in `tasks/`, from ONE read each.

    The single board scan of a keep-going fire: `_board_summary_bit` and `_owner_mandate_bit`
    both consume it, so the board is read once per fire, not once per bit. The mandate value
    is the raw frontmatter text ("" when absent) — validation is `_owner_mandate_bit`'s job.
    Best-effort: any fault yields [] (one log line) and never raises.
    """
    try:
        import trdd_common  # noqa: PLC0415 - lazy, mirrors the sibling helpers here

        cards: list[tuple[str, str, str]] = []
        for _scope, path in trdd_common.trdd_files("tasks", str(state.project_root())):
            uid = trdd_common.extract_uid(path.name)
            if not uid:
                continue
            try:
                with path.open("r", encoding="utf-8", errors="replace") as f:
                    head = f.read(trdd_common.HEAD_BYTES)
            except OSError:
                continue
            _, column = trdd_common.parse_state_text(head)
            cards.append((uid, column, trdd_common.frontmatter_field(head, "owner-mandate")))
        return cards
    except Exception as exc:  # noqa: BLE001 -- a board read must never break the always-on nudge
        state.log_line("dispatch", f"keep-going: board scan failed: {exc!r}")
        return []


_OWNER_MANDATE_UID_RE = re.compile(r"[A-Z0-9]{8}")
_OWNER_MANDATE_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _owner_mandate_bit(cards: list[tuple[str, str, str]]) -> str:
    """A POINTER to the open card(s) that record an owner's standing instruction, or "".

    WHY (issue 338 proposal 5): a session that stood down after a clear forgot what the owner
    had mandated long ago. The janitor names the card but NEVER quotes it — a relayed quote can
    be forged, truncated, or outlive the scope the owner gave it, whereas the card (verbatim
    text, original session id and timestamp) is the record the session reads for itself.

    The field: `owner-mandate: YYYY-MM-DD` in a TRDD's frontmatter, set ONLY on a card whose
    body quotes the owner verbatim and names the original message's session id + timestamp.
    It expires when the card leaves the open columns (any terminal column, via
    `trdd_common`'s own sets). Validation is strict: a card whose filename id is not 8
    uppercase base36 chars, or whose value is not exactly an ISO date, is ignored and its
    text is never echoed. Several valid cards: newest date first, then ` (+N more)`.
    Best-effort: any fault yields "" (one log line) and never raises.
    """
    try:
        import session_continuity  # noqa: PLC0415 -- sibling lib, lazy like the keep-going phase
        import trdd_common  # noqa: PLC0415 - lazy, mirrors the sibling helpers here

        found: list[tuple[datetime, str]] = []
        for uid, column, value in cards:
            if trdd_common.is_terminal_column(column) or trdd_common.is_done_column(column):
                continue
            if not _OWNER_MANDATE_UID_RE.fullmatch(uid) or not _OWNER_MANDATE_DATE_RE.fullmatch(value):
                continue
            try:
                found.append((datetime.fromisoformat(value), uid))
            except ValueError:
                continue
        if not found:
            return ""
        found.sort(key=lambda item: (item[0], item[1]), reverse=True)
        when, uid = found[0]
        # `when` is a naive local midnight; astimezone() makes it an aware ISO string, so the age uses the same
        # clock basis as the owner bit's `age_words(ts)` (naive ts would be read as UTC).
        age = session_continuity.age_words(when.astimezone().isoformat())
        more = f" (+{len(found) - 1} more)" if len(found) > 1 else ""
        return (
            f"a card records an owner mandate: TRDD-{uid} ({when.date().isoformat()}, {age}) — read its STATE for "
            f"scope, limits and the original message; the owner's newest message overrides it{more}"
        )
    except Exception as exc:  # noqa: BLE001 -- a mandate pointer must never break the always-on nudge
        state.log_line("dispatch", f"keep-going: owner mandate bit failed: {exc!r}")
        return ""


_ATTENTION_COLUMNS = (
    "blocked",
    "failed",
    "approval",
    "design",
    "design_ai_review",
    "design_human_review",
    "human_review",
    "planned",
)
# A GitHub issue reference is a legitimate non-TRDD blocker — only a bare descriptive token
# (`owner-decision-…`, `awaiting-live-…`) means nobody but a human can ever resolve it. The
# board's real issue blockers are `owner/repo#N` shaped (`ai-maestro#151`, `AgentlensPro#19` —
# trdd_common's own `ai-maestro#102` example), not the bare `#N` this used to require; a bare
# `#N` is still accepted (optional owner/repo prefix) since nothing forbids it.
_ISSUE_REF_RE = re.compile(r"^(?:[\w.-]+/)?[\w.-]*#\d+$")
_ATTENTION_EVERY_ENV = "CLAUDE_PLUGIN_OPTION_ATTENTION_EVERY_FIRES"
_ATTENTION_EVERY_DEFAULT = 6
_ATTENTION_COUNTER_FILE = "attention-fire-counter.txt"
_ATTENTION_LAST_IDS_FILE = "attention-last-ids.txt"


# Terminal columns split into two very different fates for a card that CITES them as a
# blocker (TRDD-1PDCPIZC follow-up #1). `trdd_common.is_terminal_column` keeps its documented
# "any terminal blocker is stale" meaning for its other callers (e.g. `_directive_task_is_
# terminal` — a finished task is a finished task, full stop); this finer split exists only
# because `_blocked_reason` must tell a human WHAT to do about the stale block, and "unblockable"
# is not a safe verdict for all of them: a `blocked` card citing a `refused`/`cancelled`/`failed`
# blocker would get restored to its `pre-block-column:` on the next drain pass as if the
# dependency had shipped — it never will, and the dependent needs a human RULING (re-scope,
# re-target, or itself cancel), not a silent unblock.
_DONE_BLOCKER_COLUMNS = frozenset({"complete", "completed", "published", "live"})
_DECISION_BLOCKER_COLUMNS = frozenset({"refused", "cancelled", "failed"})


def _classify_blocker_column(column: str, uid: str, columns: dict[str, str], heads: dict[str, str], trdd_common: Any) -> str:
    """Classify ONE resolved `blocked-by:` id's column: "unblockable" / "decision-needed" / "".

    "" means the blocker is still open (or, for a superseded blocker, its replacement is) —
    a plain, currently-valid block. `superseded` is resolved one hop via `superseded-by:`
    (depth 1 only, per TRDD-1PDCPIZC follow-up #1's spec — no further chase even if the
    replacement was itself superseded again): an unreadable head or an empty/unresolvable
    `superseded-by:` degrades to "decision-needed" rather than guessing.
    """
    if column in _DONE_BLOCKER_COLUMNS:
        return "unblockable"
    if column in _DECISION_BLOCKER_COLUMNS:
        return "decision-needed"
    if column == "superseded":
        head = heads.get(uid)
        if head is None:
            return "decision-needed"
        targets = trdd_common.superseded_by_ids(head)
        if not targets:
            return "decision-needed"
        target_column = columns.get(targets[0])
        if target_column is None:
            return "decision-needed"
        if target_column in _DONE_BLOCKER_COLUMNS:
            return "unblockable"
        if target_column in _DECISION_BLOCKER_COLUMNS:
            return "decision-needed"
        return ""
    return ""


def _blocked_reason(head: str, columns: dict[str, str], heads: dict[str, str] | None = None) -> str:
    """Classify a `blocked` card's `blocked-by:` claim: "unblockable", "decision-needed", or "".

    "unblockable": every named TRDD id has already reached a DONE column (complete/completed/
    published/live), or resolves via a `superseded` hop to one — the card is stuck citing a
    blocker that can never drain it.
    "decision-needed": at least one `blocked-by:` element is neither a TRDD id nor a `#N`
    issue reference (a bare descriptive token like `owner-decision-…` nobody was ever asked to
    resolve), OR at least one resolved id is `refused`/`cancelled`/`failed` (or chases via
    `superseded-by:` to one of those, or to nothing resolvable) — the dependency will never
    land, so the dependent needs a human RULING, not a silent unblock.
    "" is a plain, currently-valid block — nothing extra worth saying.
    Best-effort: any parse fault (including a missing lib) degrades to "" — never breaks the
    survival pulse.
    """
    try:
        import trdd_common  # noqa: PLC0415 - lazy, mirrors the sibling helpers here

        m = trdd_common.FM_BLOCKED_BY_RE.search(head)
        if not m:
            return ""
        raw = trdd_common.parse_flow_list(m.group(1))
        if not raw:
            return ""
        ids = trdd_common.blocked_by_ids(m.group(1))
        issue_refs = sum(1 for el in raw if _ISSUE_REF_RE.match(el))
        if len(raw) - len(ids) > issue_refs:
            return "decision-needed"
        if ids:
            # `columns` is now built from EVERY design folder (tasks/archived/proposals/
            # refused), so a missing entry means the id genuinely resolves nowhere — a
            # typo or a cross-project reference this board can't see — not "terminal by
            # proxy". Flag it for a human rather than silently declaring the card
            # unblockable; only a fully-resolved set can be unblockable.
            resolved_columns = [columns[i] for i in ids if i in columns]
            if len(resolved_columns) < len(ids):
                return "decision-needed"
            classified = [
                _classify_blocker_column(c, i, columns, heads or {}, trdd_common)
                for c, i in zip(resolved_columns, ids)
            ]
            if any(c == "decision-needed" for c in classified):
                return "decision-needed"
            if all(c == "unblockable" for c in classified):
                return "unblockable"
        return ""
    except Exception:  # noqa: BLE001 -- a classification bug must never break the nudge
        return ""


def _attention_summary() -> tuple[str, str]:
    """The ATTENTION clause (columns `_board_summary_bit` never names) + its id signature.

    WHY (TRDD-1PDCPIZC, USER 2026-09-03): `_board_summary_bit` only ever named the WORK
    columns — 21 `blocked` cards and a `design` card sat invisible through a whole night of
    heartbeats because nothing on the nudge ever named them. These columns are exactly the
    ones where NOBODY is actively working: `blocked`/`failed` are stalled, `design*` and
    `human_review`/`planned` are awaiting a human decision.

    Returns `(clause, ids_signature)` — `ids_signature` is the sorted `"col:uid"` set across
    every attention column, used by the caller to detect "a card just entered an attention
    column" independent of the periodic cadence. Both are `("", "")` when there is nothing to
    report. Best-effort: an unreadable board must never break the survival pulse.
    """
    try:
        import trdd_common  # noqa: PLC0415 - lazy, mirrors the sibling helpers here

        project_root = str(state.project_root())
        columns: dict[str, str] = {}
        heads: dict[str, str] = {}
        for _scope, path in trdd_common.trdd_files("tasks", project_root):
            uid = trdd_common.extract_uid(path.name)
            if not uid:
                continue
            try:
                head = path.read_text(encoding="utf-8", errors="replace")[
                    : trdd_common.RECONCILE_BYTES
                ]
            except OSError:
                continue
            _, column = trdd_common.parse_state_text(head)
            columns[uid] = column
            heads[uid] = head
        # `_blocked_reason` resolves each `blocked-by:` id against `columns` — a
        # `blocked` card can legitimately cite an id that has already been archived
        # (or a proposal/refused one), so index every design folder too, via the same
        # helper `_directive_task_is_terminal` uses. Only `tasks/` ids (in `heads`
        # below) can populate `by_column` (attention columns only ever live there);
        # this merge exists purely so a resolvable-but-non-open id doesn't get
        # mistaken for "resolves nowhere" (`decision-needed`) by `_blocked_reason`. The
        # `heads` merge (not just `columns`) is what lets a `superseded` blocker chase its
        # `superseded-by:` — that field lives in the blocker's OWN head, which may sit in
        # any design folder, not just `tasks/`.
        all_columns, all_heads = _all_folders_columns(project_root, trdd_common)
        for uid, column in all_columns.items():
            columns.setdefault(uid, column)
        for uid, other_head in all_heads.items():
            heads.setdefault(uid, other_head)
        by_column: dict[str, list[str]] = {}
        for uid in heads:
            # Iterate `heads` (tasks/ only), never `columns` — `columns` now also
            # carries archived/proposals/refused ids for blocked-by resolution, and
            # those must never surface as an OPEN attention card.
            column = columns[uid]
            if column in _ATTENTION_COLUMNS:
                by_column.setdefault(column, []).append(uid)
        if not by_column:
            return "", ""
        signature = "|".join(
            f"{col}:{uid}" for col in _ATTENTION_COLUMNS for uid in sorted(by_column.get(col, []))
        )
        parts = []
        for col in _ATTENTION_COLUMNS:
            ids = sorted(by_column.get(col, []))
            if not ids:
                continue
            if col == "blocked":
                reasons = {u: _blocked_reason(heads[u], columns, heads) for u in ids}
                unblockable = [u for u in ids if reasons[u] == "unblockable"]
                decision = [u for u in ids if reasons[u] == "decision-needed"]
                clause = f"{len(ids)} blocked"
                flagged = []
                for label, flagged_ids in (
                    ("unblockable", unblockable),
                    ("decision-needed", decision),
                ):
                    if not flagged_ids:
                        continue
                    shown = ", ".join(f"TRDD-{u}" for u in flagged_ids[:3])
                    more = f" +{len(flagged_ids) - 3} more" if len(flagged_ids) > 3 else ""
                    flagged.append(f"{len(flagged_ids)} {label}: {shown}{more}")
                if flagged:
                    clause += " (" + "; ".join(flagged) + ")"
                else:
                    shown = ", ".join(f"TRDD-{u}" for u in ids[:3])
                    more = f" +{len(ids) - 3} more" if len(ids) > 3 else ""
                    clause += f" ({shown}{more})"
                parts.append(clause)
            else:
                shown = ", ".join(f"TRDD-{u}" for u in ids[:3])
                more = f" +{len(ids) - 3} more" if len(ids) > 3 else ""
                parts.append(f"{len(ids)} {col} ({shown}{more})")
        return "attention: " + "; ".join(parts), signature
    except Exception:  # noqa: BLE001 -- a board read must never break the always-on nudge
        return "", ""


def _attention_gate(sd: Path, ids_signature: str) -> bool:
    """True iff this fire should carry the attention clause: the very first fire ever, every
    Nth fire since the last one that carried it, or any fire whose attention-id set changed.

    Fires-since-last-emit is tracked in a counter file reset to 0 on every emission, so
    "every Nth" means Nth-since-last-shown, not a raw modulo of all-time fires. The id-set
    change check is independent of the cadence — a NEW blocked/design/etc. card is announced
    on the very next fire regardless of where the counter sits. Best-effort: any I/O fault
    fails open (emit) — a missed attention line is worse than a repeated one.
    """
    counter_file = sd / _ATTENTION_COUNTER_FILE
    last_ids_file = sd / _ATTENTION_LAST_IDS_FILE
    try:
        first_fire = not counter_file.is_file()
        raw = counter_file.read_text(encoding="utf-8").strip() if not first_fire else ""
        count = state.coerce_int(raw, 0) + 1
        every = state.coerce_int(
            os.environ.get(_ATTENTION_EVERY_ENV, ""),
            _ATTENTION_EVERY_DEFAULT,
            detector_name="keep-going-nudge",
            var_name=_ATTENTION_EVERY_ENV,
        )
        if every <= 0:
            every = _ATTENTION_EVERY_DEFAULT
        last_ids = last_ids_file.read_text(encoding="utf-8").strip() if last_ids_file.is_file() else None
        ids_changed = last_ids is not None and last_ids != ids_signature
        due = first_fire or (count % every == 0) or ids_changed
        if due:
            state.atomic_write(counter_file, "0")
            state.atomic_write(last_ids_file, ids_signature)
        else:
            state.atomic_write(counter_file, str(count))
        return due
    except Exception:  # noqa: BLE001 -- a cadence bug must never silence the attention line
        return True


def _open_issues_bit() -> str:
    """One clause counting the repo's open GitHub issues, from the issues-watch seen-map.

    Deliberately reads the DETECTOR'S persisted snapshot instead of calling `gh` — the nudge
    runs on every fire and must stay network-free; the github-issues-watch detector already
    keeps `issues-watch-seen.json` ({number: updatedAt} of the open issues it tracks)
    current on its own cadence. Absent or unreadable ⇒ no clause, never a guess.
    """
    try:
        import json  # noqa: PLC0415 - lazy, matches this file's helper-import convention

        seen = json.loads(
            (state.state_dir() / "issues-watch-seen.json").read_text(encoding="utf-8")
        )
        n = len(seen) if isinstance(seen, dict) else 0
        return f"{n} open GitHub issue(s) on this repo (browse: /janitor-findings)" if n else ""
    except (OSError, ValueError):
        return ""


def _uncommitted_work_bit() -> str:
    # WHY: the owner directive of 2026-09-24 names uncommitted work, and the nudge listed the
    # board but not the tree (TRDD-ADIGRD0T). Clean/non-repo/git failure ⇒ "" (never raises).
    # The count is stated WITHOUT an instruction to commit: untracked entries may belong to
    # another session, and files are staged by name, never wholesale.
    try:
        import git_utils  # noqa: PLC0415 - lazy, matches this file's helper-import convention

        proc = git_utils.run_git_readonly(
            ["git", "status", "--porcelain"], cwd=state.project_root(), timeout=5
        )
        n = len(proc.stdout.splitlines()) if proc.returncode == 0 else 0
        return (
            f"{n} uncommitted entr(y/ies) in the working tree (git status; untracked files included, they may not be yours)"
            if n
            else ""
        )
    except Exception as exc:  # noqa: BLE001 -- a git probe must never break the always-on nudge
        state.log_line("dispatch", f"uncommitted-work bit skipped: {exc!r}")
        return ""


_KEEP_GOING_USER_IDLE_ENV = "CLAUDE_PLUGIN_OPTION_KEEP_GOING_USER_IDLE_S"
_KEEP_GOING_USER_IDLE_DEFAULT = 600
_KEEP_GOING_AGENT_STALE_ENV = "CLAUDE_PLUGIN_OPTION_KEEP_GOING_AGENT_STALE_S"
_KEEP_GOING_AGENT_STALE_DEFAULT = 900


def _user_idle_seconds(now: int) -> int | None:
    """Seconds since the last genuine user prompt in THIS pane, or None when unreadable/absent.

    Source: `_presence_last_input_epoch` (bumped only by a real user prompt — never a cron
    `[janitor-...]` fire). None covers every "cannot tell" case so the caller can fail OPEN to
    idle without pretending it knows a real value.
    """
    epoch = _presence_last_input_epoch()
    return None if epoch is None else max(0, now - epoch)


def _presence_last_input_epoch() -> int | None:
    """`last_user_input_epoch` of the presence breadcrumb that speaks for THIS session, or
    None when unreadable/absent/malformed (callers fail OPEN to idle).

    PER-PANE (owner directive 2026-07-16, state.terminal_pane_key): when this pane's key
    resolves, ONLY its per-pane file is read. The machine-global file is bumped by a prompt in
    ANY session, so reading it muted every session's keep-going nudge while the owner typed
    anywhere (measured 2026-10-06: 2530 "keep-going: suppressed" lines in dispatch.log). There
    is deliberately NO global fallback when a key resolves: an absent pane file means the user
    never typed here (idle), and falling back would re-introduce the cross-pane mute. Only a
    terminal exporting no pane id (Apple Terminal, headless) uses the global file.
    """
    key = state.terminal_pane_key()
    path = state.per_pane_presence_path(key) if key is not None else state.user_presence_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    value = raw.get("last_user_input_epoch")
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        return None
    return value


def _keep_going_user_idle_threshold() -> int:
    """The configured USER-IDLE threshold (default 600s), never <= 0."""
    threshold = state.coerce_int(
        os.environ.get(_KEEP_GOING_USER_IDLE_ENV, ""),
        _KEEP_GOING_USER_IDLE_DEFAULT,
        detector_name="keep-going-nudge",
        var_name=_KEEP_GOING_USER_IDLE_ENV,
    )
    return threshold if threshold > 0 else _KEEP_GOING_USER_IDLE_DEFAULT


def _keep_going_agent_stale_threshold() -> int:
    """The configured AGENT-STALE threshold (default 900s), never <= 0."""
    threshold = state.coerce_int(
        os.environ.get(_KEEP_GOING_AGENT_STALE_ENV, ""),
        _KEEP_GOING_AGENT_STALE_DEFAULT,
        detector_name="keep-going-nudge",
        var_name=_KEEP_GOING_AGENT_STALE_ENV,
    )
    return threshold if threshold > 0 else _KEEP_GOING_AGENT_STALE_DEFAULT


def _any_pending_agent_stale(now: int) -> bool:
    """True iff at least one non-stopped pending agent is NOT visibly working.

    Lifted onto `pending_agents.load_pending`/`stale_agents` (TRDD-2MLFZ7DL sub-step 1) — the
    mtime + tool-wait liveness logic itself now lives in the lib as `agent_is_live`, so this
    wrapper is just "is that set non-empty".

    Fail-open toward STALE, never toward fresh: a manifest bug degrades to "cannot prove any
    agent is working", and the whole point of the pulse is to never go silent on an unproven
    assumption.
    """
    try:
        import pending_agents  # noqa: PLC0415 - lazy, mirrors the sibling helpers here

        threshold = _keep_going_agent_stale_threshold()
        entries = pending_agents.load_pending(now)
        if not entries:
            return False
        return bool(pending_agents.stale_agents(entries, now, threshold))
    except Exception:  # noqa: BLE001 - a manifest bug must never suppress the pulse
        return True


def _board_workable_ids() -> frozenset[str]:
    """The `"{uid}:{column}"` set of every open TRDD sitting in `dev` or `todo` (TRDD-2MLFZ7DL
    sub-step 2, widened TRDD-V3BQT7QE, deduped F-3/TRDD-V3BQT7QE, keyed by column
    F-4/TRDD-V3BQT7QE). Single scan shared by `_board_has_workable_cards` (existence,
    truthiness only — the key format is transparent to it) and `_board_nudge_signature_changed`
    below (identity, for the once-per-board-state dedup) — one board read, two callers.

    Column is folded into each id (not just the bare uid) so a card that advances
    `todo -> dev` (the session pulled the card, exactly what the nudge asked for) is
    recognized as a board-state change even though the id itself is unchanged; a bare-uid
    signature could not tell that case apart from "nothing moved" and would leave a
    stalled `dev` card un-renudged.

    Raises on any read fault (never fails "empty") so both callers can tell "the board
    could not be read" apart from "the board is genuinely empty" and fail open correctly."""
    import trdd_common  # noqa: PLC0415 - lazy, mirrors the sibling helpers here

    ids: set[str] = set()
    for _scope, path in trdd_common.trdd_files("tasks", str(state.project_root())):
        uid = trdd_common.extract_uid(path.name)
        if not uid:
            continue
        _, column = trdd_common.parse_trdd_state(path)
        if column in {"dev", "todo"}:
            ids.add(f"{uid}:{column}")
    return frozenset(ids)


_BOARD_NUDGE_STAMP_FILE = "keep-going-board-nudge-stamp.json"


def _last_user_prompt_epoch() -> int | None:
    """Raw `last_user_input_epoch` from this pane's presence breadcrumb (`_presence_last_input_epoch`),
    or None when unreadable/absent/malformed. Returns the epoch itself rather than an elapsed
    count, so `_board_nudge_signature_changed` can tell whether a NEW user prompt landed since
    the last board nudge, independent of the caller's own `now`."""
    return _presence_last_input_epoch()


# TRDD-W4IZA704: re-nudge an unchanged board that holds a `dev` card every 30 min, at most 4 times.
_BOARD_NUDGE_REPEAT_S = 1800
_BOARD_NUDGE_MAX_REPEATS = 4


def _board_nudge_signature_changed(
    sd: Path, ids: frozenset[str], attn_signature: str = ""
) -> bool:
    """True iff the ZERO-pending-agent board fallback should nudge this fire: the `dev`/
    `todo` id set (keyed `"uid:column"`, F-4/TRDD-V3BQT7QE) differs from the last nudge,
    the ATTENTION id set (`attn_signature`, from `_attention_summary()`) differs, a
    user prompt landed since (F-3, TRDD-V3BQT7QE), or a `dev` card is open and the board
    nudge is due again (TRDD-W4IZA704, below).

    WHY: with zero pending agents, `_board_has_workable_cards()` alone re-nudged on
    EVERY ~15-minute fire while a `todo`/`dev` card sat untouched because nobody could
    start it (needs a human, or the owner said "queue it") — 30+ turns overnight for a
    board that never moved. This persists `{signature, prompt_epoch, nudged_at, repeats}`
    in one stamp file so an unchanged board with an idle user nudges ONCE; a user prompt
    strictly newer than the stamped one resets the dedup even when the board itself did
    not move, because the user re-engaging is itself a reason to re-anchor the nudge. The
    two id sets are folded into one comparison key (`board-ids|attn=attn-signature`, F-4/
    TRDD-V3BQT7QE) so a card newly entering `blocked`/`human_review`/etc. re-arms the
    nudge even when the `dev`/`todo` set itself is unchanged — `human_review` is exactly
    the state where only a human moves the pipeline, and the whole point of the cue is to
    say so once. The caller passes the SAME `_attention_summary()` result it also uses to
    build the attention clause — this function never recomputes it. The pending-agent
    (non-zero) path is untouched — this only gates the zero-agent fallback.

    REPEAT (TRDD-W4IZA704, owner 2026-10-10: the session idled over an open board). A card
    in `dev` claims work in flight, so once-only was too quiet: when the id set holds at
    least one `:dev` id, an unchanged board re-nudges once `_BOARD_NUDGE_REPEAT_S` have
    passed since the last emitted board nudge, at most `_BOARD_NUDGE_MAX_REPEATS` times; a
    signature change or a newer user prompt resets the count. The cap is the ONLY bound: a
    long-lived `dev` card keeps the condition true forever, and unbounded it would bring
    back the 30-turns-overnight case above. The cap is PER signature and prompt epoch, not
    a total: a janitor-typed command (`/janitor-resume`, `/janitor-arm`) still stamps
    presence, so a clear or a resume resets the count and opens up to four more repeats.
    A `todo`-only board stays once-only. A stamp
    without `nudged_at` (older format) is stamped "now" and does not nudge, so an upgrade
    cannot cause an immediate repeat.

    `prompt_epoch` is sourced from the cross-plugin presence breadcrumb
    `last_user_input_epoch` (`_last_user_prompt_epoch`) — a janitor self-typed command can
    also advance it, which is an accepted ceiling (it re-anchors the dedup slightly more
    often than a strictly human-only prompt would, never less).

    Fail-open toward nudging: an unreadable/corrupt stamp reads as "no prior nudge",
    never as "already nudged", and a failed write is swallowed — costs one extra nudge
    next fire, never a silenced one."""
    # TRDD-LH84WTL5: one session per project root gets the board nudge. Asked BEFORE the stamp
    # is read or written, so a session that loses the lease cannot consume the stamp the
    # holder still needs in order to be re-nudged on its next board change.
    now = int(time.time())
    if not _board_nudge_lease_acquire(sd, now):
        state.log_line(
            "dispatch", "keep-going: another session of this project holds the board nudge lease"
        )
        return False
    stamp_file = sd / _BOARD_NUDGE_STAMP_FILE
    signature = ",".join(sorted(ids)) + "|attn=" + attn_signature
    prompt_epoch = _last_user_prompt_epoch()
    prev_signature: str | None = None
    prev_prompt_epoch: int | None = None
    prev_nudged_at: int | None = None
    prev_repeats = 0
    try:
        raw = json.loads(stamp_file.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            sig = raw.get("signature")
            prev_signature = sig if isinstance(sig, str) else None
            pe = raw.get("prompt_epoch")
            prev_prompt_epoch = pe if isinstance(pe, int) and not isinstance(pe, bool) else None
            na = raw.get("nudged_at")
            prev_nudged_at = na if isinstance(na, int) and not isinstance(na, bool) else None
            rp = raw.get("repeats")
            prev_repeats = rp if isinstance(rp, int) and not isinstance(rp, bool) else 0
    except (OSError, ValueError):
        pass
    first_time = prev_signature is None
    signature_changed = not first_time and prev_signature != signature
    prompt_advanced = prompt_epoch is not None and (
        prev_prompt_epoch is None or prompt_epoch > prev_prompt_epoch
    )
    changed = first_time or signature_changed or prompt_advanced
    nudge = changed
    stamp = {
        "signature": signature,
        "prompt_epoch": prompt_epoch,
        "nudged_at": now,
        "repeats": 0,
    }
    if not changed:
        # Unchanged board: only a `dev` card can earn a repeat (see REPEAT in the docstring).
        stamp["prompt_epoch"] = prev_prompt_epoch
        stamp["repeats"] = prev_repeats
        if not any(i.endswith(":dev") for i in ids):
            return False
        if prev_nudged_at is None:
            pass  # old-format stamp: write nudged_at=now below, no nudge
        elif now - prev_nudged_at >= _BOARD_NUDGE_REPEAT_S and prev_repeats < _BOARD_NUDGE_MAX_REPEATS:
            stamp["repeats"] = prev_repeats + 1
            nudge = True
        else:
            return False
    try:
        state.atomic_write(stamp_file, json.dumps(stamp))
    except OSError:
        pass
    return nudge


_BOARD_NUDGE_LEASE_FILE = "keep-going-board-nudge-lease.json"
# Three missed ~15-minute heartbeats: long enough that a holder merely between fires keeps
# its lease, short enough that a dead or user-active holder frees the board within the hour.
_BOARD_NUDGE_LEASE_TTL_S = 2700


def _board_nudge_lease_acquire(sd: Path, now: int) -> bool:
    """True iff THIS session may receive the zero-agent board nudge (TRDD-LH84WTL5).

    WHY: the board is per project root, so two sessions sharing a root both read the same
    `dev`/`todo` cards and both get told "finishing a card means pulling the next" — they
    then work the same card in one tree. The stamp in `_board_nudge_signature_changed` does
    not prevent it: its `prompt_epoch` is PER PANE, so a second pane's newer prompt re-arms
    the shared stamp and nudges that session too. The lease serialises it: one holder per
    root, renewed on each of its own fires, taken over by another session only once the
    holder has not renewed for `_BOARD_NUDGE_LEASE_TTL_S` (dead session, or one the user is
    working in so it no longer reaches this branch). It must expire, or a dead holder would
    silence the board for everyone. A lease, not a "recent presence" mute: a mute would
    re-create at project scope what 79255d6e removed.

    Fail OPEN toward nudging on every uncertainty (no session id, lock or file fault, corrupt
    lease): the nudge is the night-survival pulse, and a duplicate is cheaper than silence.
    The read-decide-write runs under an exclusive flock so two simultaneous fires cannot both win.
    """
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
    if not sid:
        return True
    lease_file = sd / _BOARD_NUDGE_LEASE_FILE
    try:
        import fcntl  # noqa: PLC0415 - POSIX only; a platform without it fails open below

        with open(sd / (_BOARD_NUDGE_LEASE_FILE + ".lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            holder: str | None = None
            epoch = 0
            try:
                raw = json.loads(lease_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and isinstance(raw.get("holder"), str):
                    holder = raw["holder"]
                    e = raw.get("epoch")
                    epoch = e if isinstance(e, int) and not isinstance(e, bool) else 0
            except (OSError, ValueError):
                pass
            if holder is not None and holder != sid and now - epoch <= _BOARD_NUDGE_LEASE_TTL_S:
                return False
            state.atomic_write(lease_file, json.dumps({"holder": sid, "epoch": now}))
            return True
    except (OSError, ImportError):
        return True


def _newest_owner_message(sd: Path) -> dict[str, str] | None:
    """The owner's newest message as `{"text", "ts"}`: the session's own transcript or the
    lineage record, whichever is later; `None` when neither holds one.

    TRDD-6IFL3OXG. The record (`session_continuity.owner_record`) is a snapshot taken at a
    janitor clear and never sees what the owner types afterwards, so quoting it alone presented a
    days-old message as "the owner's last" and steered the resumed session off its real goal.
    The live transcript is the authority; the record only carries messages across a clear while
    the new transcript has none yet (or an older one). Each source fails open on its own: an
    unreadable transcript still leaves the record, and vice versa.
    """
    import external_clear  # noqa: PLC0415 -- sibling lib, lazy like the other phase imports
    import session_continuity  # noqa: PLC0415

    newest: dict[str, str] | None = None
    try:
        rec = session_continuity.owner_record(sd, os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip())
        if rec:
            newest = rec["messages"][-1]
    except Exception as exc:  # noqa: BLE001 -- a broken record must never silence the nudge
        state.log_line("dispatch", f"keep-going: owner record unavailable: {exc!r}")
    try:
        transcript = _session_transcript_path()
        live = external_clear.newest_owner_message(transcript) if transcript else None
    except Exception as exc:  # noqa: BLE001 -- an unreadable transcript must never silence the nudge
        state.log_line("dispatch", f"keep-going: transcript owner message unavailable: {exc!r}")
        live = None
    if live is None:
        return newest
    live_msg = {"ts": live[0], "text": live[1]}
    if newest is None:
        return live_msg
    live_at = session_continuity.ts_epoch(live_msg["ts"])
    record_at = session_continuity.ts_epoch(newest["ts"])
    # A live row with no usable timestamp cannot be compared, but the transcript is the authority:
    # falling back to the record there would quote the days-old message again (TRDD-6IFL3OXG).
    if live_at is None or record_at is None:
        return live_msg
    return live_msg if live_at > record_at else newest


def _phase_keep_going_nudge() -> None:
    """Emit a never-stop continue-nudge to keep an unattended session working — but ONLY
    when there is nobody visibly making progress: the USER is idle AND at least one
    pending background agent looks stalled (TRDD-TWF7DXXR).

    WHY (TRDD-TKNSTP82 Part B, user 2026-07-02; DEFAULT-ON user 2026-07-16): a healthy
    heartbeat detects drift and re-arms dead crons, but on its own it never tells an
    idle agent to keep working — so an unattended fleet went silent overnight even
    though the janitor was firing the whole time. This phase EMITS a resume-shaped nudge
    but does NOT early-return — the detector roster downstream runs exactly as before.

    THE GATE (TRDD-TWF7DXXR, measured 2026-09-15): firing unconditionally on every due
    heartbeat produced 4 identical "continue" cues in 25 minutes while every pending
    agent was alive and working — pure churn, not survival. The gate is TWO checks,
    BOTH required:
      (a) USER IDLE — `_user_idle_seconds` shows no real prompt within
          `_keep_going_user_idle_threshold()` (default 600s; missing/unreadable presence
          -> fail OPEN to idle, an unattended session must still be nudged).
      (b) AGENT STALE — `_any_pending_agent_stale` shows at least one non-stopped
          pending agent whose transcript is missing or older than
          `_keep_going_agent_stale_threshold()` (default 900s). ZERO pending agents
          (TRDD-2MLFZ7DL sub-step 2) is NOT the same claim as "every agent is live" —
          see `_board_has_workable_cards` for the fallback signal that case uses instead.
    Neither check is a new off-switch: both fail OPEN (toward emitting the nudge) on any
    read error, and there is still no lever that silences the pulse on purpose — see below.

    THERE IS NO OFF SWITCH, and that is the point (owner directive 2026-07-31: *"we need
    to remove the very option of disabling the janitor features"*). It used to have two —
    a `keep-going-off` sentinel written by `/janitor-keep-going off`, and a
    `KEEP_GOING_DEFAULT=false` knob. Both were sticky, both were silent, and nothing ever
    reported that the anti-idle guard had been switched off. Measured on two hosts
    2026-07-31: `.janitor/state/keep-going-off` dated 2026-07-17 — **14 days** during which
    every heartbeat fired, correctly did nothing, and looked identical to a healthy one.
    A guard that can be silenced invisibly is not a guard; the failure mode it exists to
    prevent (a session going quiet unattended) is exactly the state it was left in.

    KNOWN TRADE-OFF, NARROWED (F-4/TRDD-V3BQT7QE): the fully-empty-board early return
    (zero `dev`/`todo` cards) still skips the attention clause outright — unchanged from
    the pre-existing `not _board_has_workable_cards()` behaviour. The OTHER branch — an
    unchanged `dev`/`todo` signature — no longer skips it: `_board_nudge_signature_changed`
    now also compares the ATTENTION id set (`attn_signature` from `_attention_summary()`,
    computed lazily once below and passed down), so a card newly entering `blocked`/
    `human_review`/etc. re-arms the nudge even while the workable-card set itself is
    unchanged. What remains left as-is is only the empty-board case: a board with zero
    `dev`/`todo` cards returns before either id set is consulted, matching the original
    trade-off note.

    Firing is bounded, not a runaway: each fire is one already-scheduled heartbeat turn and
    the nudge adds a single line to it. Re-firing on EVERY due heartbeat that passes the
    gate is the whole "never stop" point — a one-time nudge would miss a session idle
    across several fires. Exactly ONE exception survives beyond the gate, and it is a
    de-duplicator rather than a mute: the single fire immediately after a rate-limit /
    post-compact resume cue, which already said "continue" and carried the directive too.
    See _keep_going_muted_by_recent_resume.
    """
    sd = state.state_dir()
    now = int(time.time())
    # DEDUPE (TRDD-QW6RVAKN) — the ONE case that skips a nudge. It does not
    # weaken "always nudges": we are deferring to a [janitor-resume] cue that fired ONE
    # heartbeat ago and carried a resume DIRECTIVE — a strictly stronger nudge than this
    # generic one. Repeating it is duplication, not survival; the nudge resumes next fire.
    # It is time-bounded (~1 fire) and self-clearing, which is what separates it from the
    # sticky sentinels this phase no longer has.
    if _keep_going_muted_by_recent_resume(sd, now):
        return
    # THE GATE (TRDD-TWF7DXXR) — see docstring. Both checks fail OPEN (toward emitting),
    # so a broken presence file or an unreadable manifest can never silence the pulse;
    # only PROOF that a human is present AND every pending agent is alive suppresses it.
    idle_s = _user_idle_seconds(now)
    user_idle = idle_s is None or idle_s >= _keep_going_user_idle_threshold()
    if not user_idle:
        state.log_line("dispatch", f"keep-going: suppressed (user active {idle_s}s ago)")
        return
    # `_attention_summary()` re-reads every open TRDD, so it is computed LAZILY — only after
    # the cheap early returns below (all agents live / empty board), never before them
    # (review finding on F-4, 2026-09-16) — and exactly ONCE per fire: the zero-agent board
    # dedup consumes the signature first, the attention clause near the end reuses it.
    attn: tuple[str, str] | None = None
    # TRDD-2MLFZ7DL sub-step 2 (H-a's open question), widened TRDD-V3BQT7QE: with ZERO
    # pending agents, `_any_pending_agent_stale` trivially returns False ("nothing to
    # prove is stale"), which used to land in the exact same suppression branch as
    # "every agent is live" — a session that genuinely finished its work and a session
    # with an open `dev`/`todo` card nobody is touching were indistinguishable. The
    # board itself is the tie-breaker.
    agent_total = _pending_agent_count()
    if agent_total == 0:
        try:
            workable_ids: frozenset[str] | None = _board_workable_ids()
        except Exception:  # noqa: BLE001 - an unreadable board must never go quiet
            workable_ids = None
        if workable_ids is not None and not workable_ids:
            state.log_line("dispatch", "keep-going: suppressed (no pending agents, no dev/todo card)")
            return
        attn = _attention_summary()
        if workable_ids is not None and not _board_nudge_signature_changed(
            sd, workable_ids, attn[1]
        ):
            state.log_line(
                "dispatch",
                f"keep-going: board unchanged since last nudge ({len(workable_ids)} cards) — quiet",
            )
            return
    elif not _any_pending_agent_stale(now):
        state.log_line("dispatch", f"keep-going: suppressed (all {agent_total} agents live)")
        return
    if attn is None:
        attn = _attention_summary()
    attn_clause, attn_signature = attn
    # D5 (TRDD-82JRK0CY): the bare [janitor-resume] token + its single prose note are
    # emitted together at the end via _emit_decision (auto-flush + payload defang). This
    # phase does NOT early-return once the gate above is passed — see the docstring — but
    # funneling it keeps the marker shape uniform and marks the fire non-quiet so
    # _emit_quiet_if_idle stays silent.
    # W4 (TRDD-82OP4EN9): point the nudge at the ACTUAL pending work when we can
    # name it — a generic "continue" lets an idle session answer "nothing to do"
    # and stall; a pointer to the directive file / the pending-agents manifest
    # re-anchors it every fire. Both probes are fail-open (a broken pointer must
    # never silence the nudge — the nudge IS the night-survival pulse).
    bits: list[str] = []
    # Issue 338: FIRST, the owner's newest message, so a session that stood down after a clear
    # is re-anchored on what the owner actually said. TRDD-6IFL3OXG: the newest of the live
    # transcript and the lineage record (see `_newest_owner_message`); the record alone went
    # stale the moment the owner typed anything after the clear. Fail-open like the probes below.
    try:
        import session_continuity  # noqa: PLC0415 -- sibling lib, lazy like the other phase imports

        newest = _newest_owner_message(sd)
        if newest:
            # TRDD-0TSG80CL: collapse whitespace BEFORE _clean (it keeps newlines, which split the
            # one-line [janitor-resume] payload across stdout lines; the 160 cap then counts collapsed text).
            owner_text = " ".join(newest["text"].split())
            bits.append(
                f"owner's last message ({session_continuity.age_words(newest['ts'])}): "
                f"«{session_continuity._clean(owner_text, 160)}»"
            )
    except Exception as exc:  # noqa: BLE001 -- a broken message must never silence the nudge
        state.log_line("dispatch", f"keep-going: owner message unavailable: {exc!r}")
    try:
        directive_file = state.state_dir() / "resume-directive.txt"
        if directive_file.is_file() and directive_file.stat().st_size > 0:
            # janitor#185: a directive naming an already-SHIPPED TRDD is stale content,
            # not a current target — degrade to the generic form below instead of
            # re-citing it forever. See _directive_task_is_terminal's docstring.
            try:
                directive_text = directive_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                directive_text = ""
            age_s = max(0, int(time.time()) - int(directive_file.stat().st_mtime))
            if _directive_is_stale_by_age(age_s):
                # janitor#264: the AGE bound, which is the case #185's TRDD check cannot
                # reach. That check FAILS OPEN when the directive names no TRDD at all —
                # deliberately, because most agent-authored handoffs point at a handoff FILE
                # instead and nothing can verify those. The reporter's directive was exactly
                # that shape: it claimed the work was "COMPLETE and shipped (v13.3.0 +
                # v13.3.1)" in prose, named no TRDD, and so was re-cited as "the current
                # target" on ~40 consecutive fires across six hours — by which time the
                # project had shipped through v13.3.8 and the directive would have talked a
                # resuming agent OUT OF the fixes it was making.
                #
                # Age is the one staleness signal that needs no understanding of the content,
                # which is precisely why it covers the gap. A directive is written at
                # compact/clear time to be consumed by the next resume; one that has sat
                # untouched for hours is describing a session state that has moved on,
                # whatever it says. Degrade to the SAME safe generic form #185 uses — the
                # nudge itself must keep firing (it is the night-survival pulse), it just
                # stops attaching a frozen payload to it.
                pass
            elif not _directive_task_is_terminal(directive_text):
                bits.append("read .janitor/state/resume-directive.txt for the current target")
    except OSError:
        pass
    n = agent_total
    if n:
        # Advisory, not imperative (TRDD-PGN5XSHA): the janitor has no TaskStop hook, so a
        # deliberately killed agent CANNOT be auto-detected here — one of these `n` may be an
        # agent this session just stopped on purpose, and a SendMessage resumes it from its
        # transcript, re-entering the exact wedge the kill escaped. Confirm, don't obey blind.
        bits.append(
            f"{n} background agent(s) pending — before resuming any via SendMessage, confirm"
            " each is still wanted (one may be an agent you deliberately stopped)"
            " (ids in .janitor/state/pending-agents.json)"
        )
        # Pay for the advertisement (janitor bug reported by ai-maestro 2026-08-28). This is
        # the SECOND emit path: `directive_lines()` lists agents and spends a nudge each, but
        # this pulse advertised the same entries as a COUNT and spent nothing — so an entry
        # surfaced only here could never reach `nudges >= MAX_NUDGES`, and the age sweep is
        # guarded on `nudges == 0`, which such an entry is not. It rode the 7-day backstop,
        # re-inviting a resume on every fire. That matters because a DIED agent re-runs the
        # request that killed it (janitor#75); the 3-nudge cap IS the mitigation.
        #
        # Charged AFTER the append, never inside `_pending_agent_count()`, so a spend always
        # corresponds to a line the reader actually saw — a counter that charges for an
        # advertisement it did not make is the same class of bug in the other direction.
        _spend_pending_agent_nudges()
    # The BOARD and the open-issues count ride on every nudge (USER, 2026-09-01): "continue
    # your pending task" alone let a session that finished its task idle over a board with
    # open cards. Appended AFTER the directive/agent bits so the current target stays first.
    # The owner-mandate pointer (issue 338 proposal 5) rides just before the board bit; ONE
    # `_board_cards()` scan feeds both.
    board = _board_cards()
    for extra in (_owner_mandate_bit(board), _board_summary_bit(board), _open_issues_bit(), _uncommitted_work_bit()):
        if extra:
            bits.append(extra)
    if agent_total == 0:
        # TRDD-W4IZA704: zero-agent board nudge; the session may be waiting on a background run.
        bits.append("if you are waiting on a background run, pull the next card meanwhile (trddgrep next)")
    # The ATTENTION clause (TRDD-1PDCPIZC, USER 2026-09-03) is GATED, unlike the two above —
    # it would otherwise dominate every single nudge on a board that has any blocked card at
    # all. Gating is by cadence (every Nth fire) OR by a genuine change in which cards need
    # attention, so a fresh block is still announced within one beat regardless of the cadence.
    # `attn_clause`/`attn_signature` come from the single lazy `_attention_summary()` call
    # above — never recomputed here (F-4/TRDD-V3BQT7QE).
    if attn_clause and _attention_gate(sd, attn_signature):
        bits.append(attn_clause)
    if bits:
        note = "continue your pending task (keep-going mode) — " + "; ".join(bits)
    else:
        # There is no lever to offer any more and none is named on purpose: the
        # old text ended in "run /janitor-keep-going off", which handed every idle session a
        # one-command way to silence the night-survival pulse permanently — and issue #74
        # had already shown sessions reaching for it while merely BLOCKED ON A HUMAN
        # DECISION, i.e. exactly when the guard matters most. Saying so briefly is now the
        # whole of the correct response; the nudge costs one line and repeating it is the
        # design, not a bug to be suppressed.
        note = (
            "continue your pending task (keep-going mode) — if the work is genuinely finished, "
            "or you are blocked on a human decision, say so briefly and stop; there is no "
            "off-switch to run and none is needed"
        )
    # WHY: the suppressed/unchanged branches log but this emit branch did not, so a
    # delivered nudge was invisible in dispatch.log and TRDD-HYTKG53C could not be
    # verified from logs (TRDD-VP4UJ947). Log to the file only: stdout is the token stream.
    state.log_line(
        "dispatch",
        f"keep-going: nudge emitted ({agent_total} pending agents, board signature {attn_signature})",
    )
    _emit_decision("[janitor-resume]", [note])


def _phase_heartbeat_cost() -> None:
    """Record the PREVIOUS fire's exact token+dollar cost via a user-configured CLI
    (janitor#78, opt-in via ``CLAUDE_PLUGIN_OPTION_HEARTBEAT_COST_COMMAND``).

    The command (e.g. the AgentLens ``agentlens-heartbeat-cost.js --oneline`` client)
    reports the last fully-SETTLED fire — an OTEL body carries no request_id, so a
    call's tokens become knowable only once the NEXT call is written; the in-flight
    fire can never see its own final response. At a 5-minute cadence, fire N records
    exactly what fire N-1 cost. That also means WHERE in this fire the phase runs is
    immaterial to correctness, so it sits with the cheap survival phases — the measured
    series is what decides whether a cadence is worth keeping.

    The line goes to the ``heartbeat-cost`` LOG, never to stdout. This is the
    load-bearing choice: the heartbeat's zero-output contract means every byte a fire
    prints forces the model to spend output tokens surfacing it on EVERY fire —
    a per-fire stdout cost line would tax the exact thing it exists to measure. The
    user is studying the SERIES, and a greppable log file is the series. (log_line's
    structural rotation bounds it — the S3/S4 append invariant.)

    The command string is config, not code: the CLI lives in a machine-local checkout
    (not yet published), so hard-coding a path here would break every other machine.
    Fail-open per the issue's own contract: a non-zero exit, timeout, missing binary,
    or unparseable command string means "no cost line this fire" — never block, never
    print. Skipped-fire gaps (the rate-limit / compact early-returns) self-heal:
    the next invocation reports whatever fire settled last, so the series has holes,
    never wrong values.
    """
    raw = os.environ.get("CLAUDE_PLUGIN_OPTION_HEARTBEAT_COST_COMMAND", "").strip()
    if not raw:
        return  # DEFAULT-OFF — the dependency is opt-in, machine-local tooling
    try:
        import shlex  # stdlib -- local import keeps module scope lean

        argv = shlex.split(raw)
    except ValueError as exc:  # unbalanced quotes in the configured string
        state.log_line("dispatch", f"heartbeat-cost command unparseable: {exc}")
        return
    if not argv:
        return
    # detector_name="dispatch" ON PURPOSE: run_subprocess logs its failure line to
    # <detector_name>.log, and pointing that at "heartbeat-cost" would salt the cost
    # SERIES with error lines every fire the CLI is down. Diagnostics belong in
    # dispatch.log; heartbeat-cost.log stays a pure, greppable series.
    proc = state.run_subprocess(argv, timeout=20.0, detector_name="dispatch")
    if proc is None or proc.returncode != 0:
        return  # fail-fast CLI contract: non-zero == "no cost line this fire"
    line = (proc.stdout or "").strip().splitlines()
    if line and line[0].strip():
        state.log_line("heartbeat-cost", line[0].strip())


def _phase_self_cost_alarm() -> None:
    """Persist heartbeat budget crossings to a control-plane log without agent context."""
    try:
        budget = state.coerce_int(
            os.environ.get("CLAUDE_PLUGIN_OPTION_HEARTBEAT_SELF_BUDGET"), 0
        )
        if budget <= 0:
            return
        sd = state.state_dir()
        cost = tm.heartbeat_cost_7d(
            tm.load_log(sd / "token-meter.jsonl"), now=int(time.time())
        )
        if cost < budget:
            return
        today = datetime.now().astimezone().strftime("%Y%m%d")
        # WHY (TRDD-JWIGGMH0): a dedicated control-plane record preserves the owner-readable
        # crossing without placing usage, cost, or budget telemetry in stdout or agent findings.
        key = f"self-cost@{today}:{cost // budget}"
        line = dedupe.emit_once(
            sd / "self-cost-seen.txt",
            key,
            f"7d heartbeat cost {cost} weighted tokens >= budget {budget}",
        )
        if line is not None:
            state.log_line("heartbeat-cost-control-plane", line)
    except Exception as exc:  # noqa: BLE001 - metering must never break a fire
        state.log_line("dispatch", f"self-cost phase failed: {exc}")


def _phase_user_presence_breadcrumb() -> None:
    """Refresh the cross-plugin user-presence breadcrumb's liveness stamp.

    Writes ~/.aimaestro/state/user-presence.json's `written_at_epoch` on every
    fire (the heartbeat firing IS the liveness proof the MANAGER's
    presence tracker reads as a server-down fallback — TRDD-fb4850b5). It does
    NOT touch `last_user_input_epoch` — that field is owned by the
    UserPromptSubmit hook and reflects genuine user input, not cron ticks.

    Cheap (one read + one atomic write) and best-effort: `refresh_user_presence_
    written_at` swallows OSError internally, and this wrapper catches anything
    else so a breadcrumb problem can never break the heartbeat.
    """
    try:
        state.refresh_user_presence_written_at()
    except Exception as exc:  # noqa: BLE001
        state.log_line("dispatch", f"user-presence refresh failed: {exc}")


_LAST_RESUME_FILE = "last-resume.ts"
# A session that emitted a [janitor-resume] cue within this window counts as
# ACTIVELY WAITING (used by the idle-compact/idle-clear phases below). This is the
# ONLY way those phases can see a rate-limit or post-compact resume at all: both
# resume phases UNLINK their flag and early-return from main() before either phase
# runs, so reading the flags there is dead code.
# Without this stamp a rate-limited unattended session would be treated as idle and
# retried too slowly — and a post-resume session doing unattended work writes no
# user-presence breadcrumb, so it would read as idle while it works.
_RESUME_RECENCY_WINDOW_S = 1800  # 30 min


def _daemon_wake_coverage_window_s() -> int:
    """How fresh `daemon-wake-covered.ts` must be to authorize a rate-limit demotion (MF4).

    The daemon re-stamps it EVERY liveness beat while it is covering an injectable, rate-limited
    pane's resume, so freshness must track that beat period: 3× tolerates two missed daemon
    beats before a covered session falls back to FAST. Reads the SAME knob the daemon's beat
    period uses, so the reader (this cadence phase) and the writer (the daemon) can never
    disagree about how long a stamp stays 'fresh'."""
    interval = state.coerce_int(
        os.environ.get("CLAUDE_PLUGIN_OPTION_DAEMON_SESSION_LIVENESS_INTERVAL"), 120
    )
    return max(60, 3 * interval)


def _daemon_wake_covered_fresh(sd: Path, now: int) -> bool:
    """True iff the daemon recently PROVED it can wake THIS pane's rate-limit resume for free
    (MF4, TRDD-X07E7HTN, D1 v1). A fresh `daemon-wake-covered.ts` means the daemon injected
    `/janitor-resume` into this pane within the coverage window, so the paid FAST poll is
    redundant and the rate-limit window may demote. STALE/ABSENT ⇒ un-injectable / never-scanned
    / #J harness / feature-off ⇒ keep FAST (the cron stays the trigger — the safe default).

    Gated on the SAME DEFAULT-OFF opt-in the daemon writes the stamp under, so a leftover stamp
    can never demote a session while the feature is disabled: the default strictly preserves
    today's cron-owned FAST-poll behavior."""
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_DAEMON_RATELIMIT_WAKE_ENABLED", False):
        return False
    covered = state.read_int_state(sd / state.DAEMON_WAKE_COVERED_FILE, 0)
    return covered > 0 and 0 <= now - covered < _daemon_wake_coverage_window_s()


def _active_waiting_signal(sd: Path, now: int) -> tuple[str, str] | None:
    """The time-sensitive wait this session is in, if any: a pending resume recovery flag, a
    RECENT resume cue (rate-limit or post-compact), a pending directive resume, or in-flight
    background agents. Fail-open (any read error -> the pending agents probe, itself fail-open).

    Returns (kind, expiry_text) for the first signal that holds, or None. kind is one of
    "recovery-flag" (no timer: clears when the resume is consumed), "resume-stamp",
    "resume-directive" (both 30-minute windows) or "agents" (a count of fresh external
    agents, never their ids). The expiry text is for diagnostics only and is a single token
    with no spaces or commas, so a caller can embed `kind:expiry` in a key=value log line:
    "<seconds>s" for the two windows, "on-consume" for the recovery flag, "<N>-running" for agents.

    `now` governs the stamp comparisons only -- the directive's age is read from the real clock,
    so this is not evaluable as-of an arbitrary time.

    Formerly the FAST-tier signal for a since-removed dynamic-cadence controller
    (TRDD-0QQX9H0G, retired by TRDD-BRHJHWW0 -- mid-session tier flips were re-arming the cron
    on every flip, several times an hour). What survives is the boolean itself: the idle-compact
    and idle-clear phases below still need "is this session waiting on something" to avoid
    shrinking/clearing a context a resume is about to need. The three signals below are all
    genuinely per-session.

    The resume signal is the `last-resume.ts` STAMP, not the `rate-limited.flag` /
    `resume-after-compact.flag` files: those are unlinked by their own phase, which
    then early-returns from main() before either idle phase runs, so testing them here
    would always read False. The stamp survives the flag, so the fire after a resume cue
    still reads as actively-waiting.

    MF4 handshake (TRDD-X07E7HTN, D1 v1): a fresh `daemon-wake-covered.ts` is the SOLE
    condition that lets a rate-limit resume stop counting as active-waiting -- the daemon owns
    the wake for free, so there is nothing left to poll for. It suppresses ONLY the resume-stamp
    reason: the coverage stamp (not `active_waiting` itself) is what authorizes that, and the
    directive / pending-agents reasons below still hold True on their own. Absent the feature
    (or its stamp) this collapses to the exact pre-existing behavior.
    """
    try:
        # RECOVERY GUARD, card 1 item 5 (TRDD-L32WC0H7; owner: "beware of ... truncating other
        # operations, like resuming after api error or model expired time limit window"). The
        # comment on the STAMP-not-FLAG design below is true only for THIS PROCESS's own phase
        # order: dispatch.py's own resume phases (_phase_rate_limit_recovery /
        # _phase_compact_resume / _phase_clear_resume) run before the idle nudges and consume
        # their flag in the SAME fire, so by the time this function runs here the flag is
        # already gone. That ordering guarantee does NOT hold for the external-clear watcher
        # (`external_handoff_clear.py`, spawned detached by
        # `scripts/hooks/on-session-start-cold-cache-clear.py` at SessionStart -- see the
        # comment above this function): it is a SEPARATE process with no relationship to this
        # session's own heartbeat phase order, so a SessionStart can spawn it WHILE a
        # rate-limit / API-error / compact / clear resume is still pending, unconsumed, on
        # disk. Racing an automatic clear into that exact window is the "truncating a resume"
        # the owner named. So the three flags are checked directly here too, best-effort and
        # fail-open like every other branch in this function.
        #
        # SHARED HELPER (card 1 follow-up item 2, TRDD-L32WC0H7): the three-flag check used to
        # be inlined here, in the SessionStart hook, and (missing entirely) in
        # `external_handoff_clear.py::_decide`. `external_clear.recovery_pending` is now the
        # ONE place the allow-list of pending-recovery flags lives, so the three callers can
        # never drift apart on which flags count. Local import to avoid a module-level cycle
        # (`external_clear` is imported the same way elsewhere in this module, e.g. the
        # `terminal_from_record` call site).
        import external_clear  # noqa: PLC0415 - shared recovery_pending helper

        if external_clear.recovery_pending(sd):
            return ("recovery-flag", "on-consume")
        last_resume = state.read_int_state(sd / _LAST_RESUME_FILE, 0)
        resume_recent = last_resume > 0 and 0 <= now - last_resume < _RESUME_RECENCY_WINDOW_S
        if resume_recent and not _daemon_wake_covered_fresh(sd, now):
            return ("resume-stamp", f"{last_resume + _RESUME_RECENCY_WINDOW_S - now}s")
        # AGE-BOUNDED, like the resume stamp above -- and for the same reason, which this
        # signal did not originally have. `resume-directive.txt` is unlinked by exactly ONE
        # consumer, `post-compact-resume.py` ("one-shot per compact"). If that compaction
        # never lands -- the soft `/compact` is only ENQUEUED, so a session that never ends
        # its turn, or is restarted first, never runs it -- the pointer is never consumed and
        # this branch pins the session to the FAST `*/5` tier FOREVER.
        #
        # Measured 2026-08-02: an idle session held FAST for 2.9 h on a directive written
        # TWO DAYS earlier (Jul 31), which agentlensPro then reported as the fleet's #1
        # IDLE_FLEET_KEEPWARM culprit inside a ~$200 window. 6x the fires, indefinitely,
        # for a wait that ended two days ago.
        #
        # Bounding the CADENCE signal does NOT delete or ignore the file: the directive is
        # still read as CONTENT by the resume phases and the nudge (dispatch.py:1712). Only
        # its claim to mean "actively waiting RIGHT NOW" expires -- which is precisely the
        # distinction the stamp already made and this branch conflated.
        directive = sd / "resume-directive.txt"
        if directive.is_file() and directive.stat().st_size > 0:
            # Against `time.time()`, NOT the passed `now`: the branch above compares a RECORDED
            # STAMP (caller's frame, correct), this compares a FILESYSTEM MTIME (not the caller's
            # frame). A directive written after `now` was sampled is fresher than `now` knows, so
            # `now - mtime` went negative and `0 <=` rejected the freshest possible signal --
            # measured: reddened the 12-min suite, passed standalone in 2 s. A future-dated
            # mtime (skew) still fails `0 <=`, which is deliberate; see TRDD-2640RYR5.
            age = time.time() - directive.stat().st_mtime
            if 0 <= age < _RESUME_RECENCY_WINDOW_S:
                return ("resume-directive", f"{int(_RESUME_RECENCY_WINDOW_S - age)}s")
    except OSError:
        pass
    # EXTERNAL agents only (TRDD-CI6ZTNB9): a janitor-spawned memory/security agent
    # is housekeeping the janitor queued, not a time-sensitive wait -- counting it
    # here would make this controller react to its own output and re-arm twice per
    # memory chore. The resume/directive signals above are legitimate and unchanged;
    # only this pending-agent term was self-perturbing.
    #
    # AGE-BOUNDED for exactly the reason the directive branch above is, which this
    # branch was missing. A manifest entry CANNOT be cleared by SubagentStop -- the
    # documented payload carries no `agent_id` (pinned by
    # test_stop_hook_without_id_is_a_noop) -- so the only cleanup is the 7-day
    # MAX_AGE_S sweep. An agent that died mid-run therefore keeps asserting "in
    # flight" for a WEEK, and this branch turned that stale assertion into a FAST
    # `*/5` pin for the same week.
    #
    # Measured 2026-08-04: 12 workflow-subagents spawned 2026-08-02 (none of whose
    # SubagentStop fired) held this session at FAST for 111 consecutive fires -- ~12
    # no-op wake-ups per hour re-reading a 180k context -- until the window-burn-rate
    # alarm surfaced this host as the fleet's top consumer at 2.6x linear pace on the
    # 7d window, projecting exhaustion 104h before reset.
    #
    # A genuinely in-flight agent still pins FAST: the bound is the SAME window the
    # resume and directive branches use, and no polling cadence helps an agent that
    # stopped reporting half a day ago. Like those branches this bounds only the
    # CADENCE claim -- the entries are still listed by the nudge and still resumable.
    # `sd` MUST flow through here: this predicate is borrowed by the external-clear
    # watcher for OTHER projects, and an ambient manifest read leaks the calling
    # session's agents into their verdicts (see _fresh_external_agent_count).
    # Count only, never ids: the caller surfaces this text in a log line.
    n_agents = _fresh_external_agent_count(now, sd)
    return ("agents", f"{n_agents}-running") if n_agents > 0 else None


def _cadence_active_waiting(sd: Path, now: int) -> bool:
    """True iff this session is waiting on something time-sensitive: a RECENT resume cue
    (rate-limit or post-compact), a pending directive resume, or in-flight background agents.
    Fail-open (any read error -> the pending agents probe, itself fail-open).

    The boolean view of `_active_waiting_signal`, which owns the signals and their rationale.
    The idle-compact and idle-clear phases still need "is this session waiting on something"
    to avoid shrinking/clearing a context a resume is about to need.
    """
    return _active_waiting_signal(sd, now) is not None


def _stamp_resume(sd: Path, now: int) -> None:
    """Record that a [janitor-resume] cue was emitted now — the idle phases' only
    view of a resume (see _cadence_active_waiting). Best-effort: a stamp failure must
    never break the resume cue itself, which is the survival-critical part."""
    try:
        state.atomic_write(sd / _LAST_RESUME_FILE, str(now))
    except OSError as exc:
        state.log_line("dispatch", f"last-resume stamp failed: {exc}")


# THE VERDICTS one detector of a fire's roster can get. They are CONSTANTS,
# not bare strings, so a typo in a comparison is a NameError at import time
# rather than a silent "always False" branch.
_VERDICT_RUN = "run"
_VERDICT_DEFERRED = "deferred"
_VERDICT_NOT_DUE = "not-due"
_VERDICT_SKIPPED = "skipped"


def _fire_pressure_reading(
    roster: list[tuple[str, int, str]],
    in_harness: bool,
) -> Any:
    """This fire's pressure reading — taken ONCE, and only when it is needed.

    FINDING 19: the probe used to be taken when the roster held ANY heavy
    detector, but the loop then SKIPS the detectors that do not run in the
    harness (`_detector_runs_in_harness`). If the only heavy detector in the
    roster is one the harness skips, the fire still paid a `ps` spawn for a
    reading it never consults. So the reading is taken only for a heavy
    detector that WOULD ACTUALLY RUN in this fire.

    ONE reading per fire, handed down to the gate: a per-detector probe
    would spawn a `ps` per heavy detector, which is exactly the cost class
    the card forbade.

    THE SENTINEL, not None: None is the LEGITIMATE "unreadable" reading and
    the fail-open one, so it cannot double as "no reading was taken".
    """
    runnable_heavy = [
        name for name, _i, _e in roster
        if name in _PRESSURE_HEAVY_DETECTORS
        and not (in_harness and not _detector_runs_in_harness(name))
    ]
    if not runnable_heavy:
        return _PRESSURE_NOT_TAKEN
    import host_pressure  # noqa: PLC0415 - lazy: only a fire that needs it probes

    return host_pressure.read_pressure()


def _run_one_detector(
    name: str,
    default_interval: int,
    env_var: str,
    *,
    in_harness: bool,
    fire_pressure: Any,
    cooldown_active: bool = False,
) -> str:
    """Run ONE detector of this fire's roster, under the host-pressure gate.

    THE ORDER IS LOAD-BEARING (finding 11a): the DUE CHECK COMES FIRST, and
    only then the gate. The gate used to be evaluated BEFORE the detector's
    own due-check, so on a busy host the log claimed a detector was
    "deferred" when it may not have been DUE AT ALL — a false statement in
    the log a human reads when asking "why did this not run?". A detector
    that was never going to run is not deferred; it simply was not due.

    RETURN VALUE: the verdict — one of the `_VERDICT_*` constants. The
    caller (`main`) uses it to build the once-per-episode line's COUNT, so
    the count is the number of detectors the gate ACTUALLY deferred, not the
    number the loop happened to walk past.

    WHY THE DECISION LIVES HERE AND NOT IN `main()`'s LOOP: this function IS
    the loop's body, so a test that exercises it exercises what a fire does.
    The loop in `main()` keeps only the iteration and the counting, which is
    where the source-order guard expects to find it.

    THE SPEC'S OWN OPTIONS, both taken (ITEM 8a): the due-check is a helper
    the caller consults before the gate (`_detector_is_due`), and the gate
    is consulted only for a detector that IS due.
    """
    if in_harness and not _detector_runs_in_harness(name):
        return _VERDICT_SKIPPED
    interval = state.coerce_int(os.environ.get(env_var), default_interval)
    # THE DUE CHECK COMES FIRST (finding 11a) — see the docstring.
    if not _detector_is_due(name, interval):
        return _VERDICT_NOT_DUE
    if _pressure_gate_blocks_detector(name, fire_pressure):
        # THE GATE NEVER STAMPS last-run, so a deferred detector STAYS DUE
        # and runs at the next calm beat instead of being skipped for its
        # whole interval.
        return _VERDICT_DEFERRED
    _run_detector(name, interval, cooldown_active=cooldown_active)
    return _VERDICT_RUN


def _pressure_announce_episode(deferred: list[str], pressure: Any) -> None:
    """The ONCE-PER-EPISODE line (finding 11b) — and the episode's close.

    THE LINE NAMES HOW MANY detectors were deferred and the READING — not one
    line per detector, and not one line per fire. The episode stamp is a FILE
    in the project's state dir, because the heartbeat is a FRESH PROCESS on
    every fire: a process-local latch would be empty on every fire and the
    line would repeat every fire, which is the repetition the daemon path has
    a whole documented discipline against.

    THE CLOSE IS A SEPARATE CLAUSE, and it reads the READING, not "nothing
    was deferred": a fire in which no heavy detector happened to be due is
    NOT evidence that the host recovered, and closing the episode on it would
    re-announce the same episode on the next fire.
    """
    if deferred:
        reading = (
            pressure.describe() if pressure is not _PRESSURE_NOT_TAKEN else "unreadable"
        )
        if not _pressure_episode_open():
            _pressure_open_episode(reading)
            state.log_line(
                "dispatch",
                f"host-pressure: deferring {len(deferred)} heavy detector(s) "
                f"under host pressure — {reading}",
            )
        return
    if (
        pressure is not _PRESSURE_NOT_TAKEN
        and pressure.calm_enough_to_clear()
        and _pressure_episode_open()
    ):
        # The host is CALM again: close the episode, so the NEXT one is
        # announced again.
        _pressure_close_episode()


def main() -> int:
    # REMOVED SERVER-LANE ENTRY (TRDD-5AFVXQKS, decision D2): `dispatcher-stub.py
    # --run-cold-cache-clear` used to run the cold-cache-clear beat here. The beat is gone
    # (owner order 2026-11-27), but the ai-maestro server may still shell out to this argv.
    # WHY it must refuse instead of simply dropping the branch: the stub execs this file with
    # argv passed through, and with no branch main() would ignore the unknown flag and run a
    # FULL heartbeat fire (phases, markers on stdout, fire stamp) on every server call. Exit 2
    # with one stderr line, before anything heartbeat-shaped, keeps the call visible and inert.
    if "--run-cold-cache-clear" in sys.argv[1:]:
        sys.stderr.write(
            "ai-maestro-janitor: --run-cold-cache-clear was removed (TRDD-5AFVXQKS); "
            "the janitor no longer clears or compacts a cold-cache session\n"
        )
        return 2

    # A janitor-launched background session (`claude --bg`, JANITOR_BG_SESSION=1) must
    # never fire heartbeat phases or dispatch: doing so would launch more background
    # sessions, a recursion (TRDD-JM1U649N). Prints nothing.
    if bg_session.is_janitor_bg_session():
        return 0

    state.init_state()

    # Fire-time stamp (TRDD-LI7ENU2A prerequisite): record EVERY fire's wall-clock
    # time, BEFORE any early-returning phase, so the cadence's real recovery-latency
    # distribution (period + cron jitter) becomes measurable from FIRE times. Nothing
    # else records a fire: token-meter's `ts` is turn-END (its `ts mod 300` is uniform
    # — it measures turn duration, not jitter) and dispatch.log logs events, not
    # fires. Bounded by log_line's structural rotation (S4); best-effort because
    # telemetry must never kill a fire.
    try:
        state.log_line("heartbeat-fires", f"fire epoch={int(time.time())}")
    except Exception as exc:  # noqa: BLE001 -- telemetry only; the fire must proceed
        # Fail-open is right here (telemetry must never block a fire), but silence
        # is not: an unlogged fire is indistinguishable from a stub that never ran.
        # stderr only (never state.log_line) -- it would fail the same path-level
        # way (TRDD-V2U2ZECI).
        # This diagnostic must never out-fail the fire it reports on: a detached
        # process with fd 2 closed still has a non-None sys.stderr, so the write
        # itself can raise -- suppress is cheaper than the crash.
        with contextlib.suppress(Exception):
            sys.stderr.write(
                f"ai-maestro-janitor: heartbeat-fires log append failed "
                f"({type(exc).__name__}: {exc}); the fire continues\n"
            )

    # D5 (TRDD-82JRK0CY): reset the per-fire decision sentinel. A production fire is one
    # process so this is a no-op there, but tests call main()/phases repeatedly in-process,
    # and _emit_quiet_if_idle keys on it — so the reset is load-bearing for correctness.
    global _decision_fired, _fire_degraded
    _decision_fired = False
    _fire_degraded.clear()

    # Phase 0: resolve this fire's MODE — full | stop. A fired turn re-reads the whole
    # session context (~618k cached tokens at the 0.1x cache-READ rate — NOT free, but 1/10
    # of the 1.0x REWRITE the next real turn pays if the cache DIES), so there are exactly
    # TWO intents:
    #   * stop        — a machine-wide /janitor-global-disarm (kill-switch, TRDD-NJ22HNC3) →
    #                   self-disarm: delete this cron so a fire costs zero (TRDD-RQ9FIFX6).
    #                   Best for LONG idle. dispatch can't call CronDelete (a session tool),
    #                   so it signals the session to run /janitor-disarm; self-limiting once
    #                   the cron is gone.
    #   * full        — the normal heartbeat (cache refresh + due detectors + daemon).
    # There is no third "keep firing but do nothing" mode any more — see
    # _resolve_heartbeat_mode for why a silent one was the bug, not the feature.
    mode = _resolve_heartbeat_mode()
    if mode == "stop":
        # Bare marker on its own line — the cron prompt maps an exact [janitor-self-disarm]
        # line to "silently run /janitor-disarm". Crons armed before that clause shipped
        # surface it verbatim (harmless) and need a one-time manual /janitor-disarm (the
        # prompt is baked at arm-time — re-arm rollout lag). D5: emitted via the funnel
        # (byte-identical bare token); no _emit_quiet_if_idle on this terminal action path.
        _emit_decision("[janitor-self-disarm]")
        return 0
    # Phase 0.05: sweep the RETIRED per-project sentinels (pause, maintenance mode, the
    # self-budget's maintenance flag). They used to gate this fire; now they are only litter
    # to remove, so the fire proceeds unconditionally.
    _sweep_retired_sentinels()

    # Phase 0.4: refresh the user-presence breadcrumb liveness stamp. Runs on
    # every fire, BEFORE the early-returning resume phases, so the
    # MANAGER's presence fallback sees a fresh written_at_epoch even on a fire
    # that exits early for a rate-limit/compact resume.
    _phase_user_presence_breadcrumb()

    # Phase 0.5: log retention.
    _phase_log_retention()

    # Phase 0.44: runaway-kill broadcast (TRDD-5G66S0HK). MUST stay ahead of the summary
    # hold below, for the same reason the rotator alarm does: a kill the owner never hears
    # about is a kill that gets repeated.
    _phase_runaway_alert()
    # Rotator and account alerts are owner-only and reach the user only through the daemon's
    # desktop notification (TRDD-1J9B7MWO), so the heartbeat must never print them.

    # Phase 0.5: THE SUMMARY HOLD (TRDD-2F3I2P18; reordered AHEAD of the clear-resume phase by
    # TRDD-QZVAEWQH). A session that was just cleared is waiting for the cleared session's own
    # SessionStart summarizer (`summarize_previous_session.py`, Jev compaction — seconds, not
    # llm-ext's minutes) to finish compacting the transcript it had BEFORE the clear. Until that
    # lands it knows nothing, so resuming it now would hand a blank session its old task list and
    # every chore at once — the owner's ruling was explicit that the resume comes AFTER the
    # injection ("at that point only we can resume all the other tasks. chron, etc.").
    #
    # MUST run before `_phase_clear_resume` (was after it — the QZVAEWQH bug): the resume phase
    # fires on `clear-observed.ts` alone, which lands ~1 minute after the clear. In the llm-ext
    # era the session-side summary could take ~10 minutes; with the old order the resume cue
    # fired first, telling the fresh turn to "read the injected SessionStart handoff summary" —
    # but SessionStart had only the OLD handoff group on disk at that point, so the directive
    # pointed at stale text and the fresh summary was never read at all (measured: AgentlensPro
    # 2026-09-02, cue at 04:25:03, summary landed ~04:34). Jev compaction now lands in seconds,
    # but the hold-before-resume ordering this fixed still matters — a fast summarizer racing a
    # resume cue is the same bug, just with less room to hit it. Checking the hold FIRST defers the
    # resume itself until the summary lands (or the TTL expires onto the mechanical fallback),
    # so `_phase_clear_resume`'s composed note can then name the fresh file directly.
    #
    # Placed ahead of every resume phase and every detector, because it is a HOLD: anything that
    # runs before it is work done into a context that is about to be replaced.
    #
    # It ends as soon as its handoff is on disk (`external_handoff_clear._handoff_ends_hold` -- no
    # release call exists), is bounded by the record's own 15-minute TTL, and `summary_hold_active` fails OPEN on a
    # missing, unreadable or malformed record. A hold is a refusal to work, so an unparseable
    # byte must never be able to wedge a host — the TTL and the fail-open are the two independent
    # guarantees that this can only ever delay a session, never strand one.
    try:
        import external_handoff_clear as _ehc  # noqa: PLC0415 - lazy: absence must not break here

        if _ehc.summary_hold_active(state.state_dir(), int(time.time())):
            state.log_line(
                "dispatch",
                "summary hold active — resume deferred until the summary lands or the hold "
                "expires",
            )
            return 0
    except Exception as exc:  # noqa: BLE001 - a broken import must not stop the heartbeat
        # WHY (TRDD-SWQXCIOS): the import and the summary-hold check are fail-open. The raise set is open (an
        # import can raise anything the module does at load), so the catch stays broad. dispatch re-emits
        # stderr into the heartbeat output, so the fault goes to the dispatch log, by exception TYPE only and
        # never its message. The log call has its own typed guard, and the fire falls through to the next
        # phase exactly as the bare pass did.
        try:
            state.log_line("dispatch", f"summary-hold check skipped ({type(exc).__name__})")
        except (OSError, RuntimeError, ValueError):
            pass

    # Phase 0.8: user-interrupt cooldown (TRDD-6P0KUSO9, narrowed by its addendum). This
    # used to exit the WHOLE fire; now it only gates the CUE phases below (every phase
    # that would restart work or nudge the owner underneath them) — the detector roster,
    # the presence breadcrumb (already run, above), and the fire-epoch log line all still
    # run regardless. `cooldown_active` is threaded into the detector loop too, so the
    # memory-maintenance detector's own markers are force-suppressed for this fire.
    cooldown_active = _phase_interrupt_cooldown()
    if cooldown_active and _decision_fired:
        # The carve-out inside `_phase_interrupt_cooldown` already emitted its own
        # [janitor-resume] for a pending rate-limit recovery — give it the same clean,
        # detector-free attention every other resume phase gets, exactly as before this
        # phase was narrowed.
        return 0

    if not cooldown_active:
        # Phase 0.9: post-CLEAR resume (TRDD-Z582IKIR P1). Runs FIRST among the resume
        # phases because it is the only one gated on an event the others cannot observe:
        # `clear-observed.ts`, stamped by SessionStart(source=clear). Ordering it first is
        # what lets the two phases below stop deleting `resume-after-clear.*` as "subsumed"
        # — that deletion consumed a PRE-marker and silently stranded the fresh session. A
        # /clear genuinely obsoletes a pending compact / rate-limit marker, so this phase
        # clears those instead, and exactly one [janitor-resume] is still emitted.
        if _phase_clear_resume():
            return 0

        # Phase 1: rate-limit recovery — if a [janitor-resume] was emitted,
        # skip drift detectors this fire so resume gets clean attention. Skipped
        # altogether while `cooldown_active` — `_phase_interrupt_cooldown` already called
        # this same flag-gated function above and it answered False (else `_decision_fired`
        # would have returned this fire already), so re-checking here would be a no-op.
        if _phase_rate_limit_recovery():
            return 0

        # Phase 1.1: post-compact resume. A context compaction leaves the REPL idle;
        # without this nudge an unattended session stalls forever after the watchdog
        # (or a native auto-compact) compacts. The PostCompact hook drops
        # resume-after-compact.flag; we surface it as a single [janitor-resume] cue
        # exactly once and return early — like rate-limit recovery — so the resume
        # gets clean attention with no detector noise this fire.
        if _phase_compact_resume():
            return 0

        # Phase 1.2 used to be a PREVENTIVE cold-COMPACT here (TRDD-D3PROACT). Retired
        # (TRDD-RAEGS1D5 card 4): the janitor never types `/compact` again. Its job — shrink a
        # large context while the cache is still warm, before the next cold event pays for it —
        # is now covered by two Jev-compaction (clear) levers instead: the Stop-boundary size
        # trigger (`on-stop-token-meter._maybe_clear`, fires within the SAME turn boundary this
        # phase used to target) and the heartbeat's own long-idle lever directly below
        # (`_phase_idle_clear_nudge`). Both clear, which — unlike compact — has no floor to hit
        # diminishing returns against.

    # Phase 1.5: heartbeat auto-renew (silent on v0.5.2+ crons). Still runs during the
    # cooldown — a silent cron-expiry renewal is not "work restarting", it is keeping the
    # heartbeat itself alive.
    _phase_heartbeat_renew()

    if not cooldown_active:
        # Phase 1.5a: never-stop keep-going nudge (TRDD-TKNSTP82 Part B). Placed AFTER the
        # renew phase so the cron is already kept alive, and BEFORE the detector roster it
        # does not gate. It emits UNCONDITIONALLY — the opt-in flag and its off-switch are
        # gone (owner directive 2026-07-31); see the phase's own docstring for why, and for
        # the single time-bounded dedupe that remains. A prior rate-limit/compact resume
        # already returned earlier in this function, so this phase is naturally skipped
        # whenever one of those already fired this turn.
        # Phase 1.5a0: long-idle CLEAR nudge (owner directive 2026-08-02). Placed immediately
        # BEFORE the keep-going nudge so that on a fire where both would speak, the clear
        # instruction is read first — "shrink, then continue" is the right order, and the
        # keep-going nudge deliberately still fires so the session does not go silent. It does
        # NOT early-return: the detector roster runs exactly as before.
        #
        # Both nudges are skipped for the duration of the interrupt cooldown — nudging the
        # owner to keep going or to /clear is exactly the "work restarting underneath them"
        # TRDD-6P0KUSO9 exists to prevent.
        _phase_idle_clear_nudge()

        _phase_keep_going_nudge()

    # Phase 1.5a2: previous-fire cost record (janitor#78, opt-in). Logs, never prints;
    # the phase's docstring carries the why.
    _phase_heartbeat_cost()

    # Phase 1.5a2b: name this project's own heartbeat spend when it passes the user's
    # weekly budget. Placed strictly AFTER all four resume/compact early-returns
    # (rate-limit / post-compact / post-clear / proactive-idle-compact) so a RECOVERY fire
    # never spends output on a cost line. It REPORTS ONLY — no cadence clamp, no mode
    # change, no [janitor-self-disarm]; the throttle it replaced is why (TRDD-ZCODD6YS,
    # reverted by the owner's "never self-disable" ruling — see the phase docstring). The
    # call site is a SECOND fail-open layer around the phase's own try/except: a metering
    # bug must never break a fire.
    try:
        _phase_self_cost_alarm()
    except Exception as exc:  # noqa: BLE001 — belt-and-suspenders: survival is best-effort
        state.log_line("dispatch", f"self-cost call failed: {exc}")

    # Phase 1.5a3 (TRDD-0QQX9H0G's tier-driven cadence, TRDD-BRHJHWW0's [janitor-renew] on
    # every tier flip) is GONE — measured 2026-08-08: 5 re-arms in ~6.5h, each a full billed
    # turn, driven by the janitor's OWN memory-chore agents flipping the tier back and forth.
    # The ONLY remaining renew trigger is `_phase_heartbeat_renew`'s 7-day cron expiry, above.
    # Per-detector last-run stamps still throttle the actual work on a quiet fire; the cadence
    # itself is now a single fixed cron (`arm_prepare.DEFAULT_CRON`, user-overridable).

    # Phase 1.55: autofix-OFF daily reminder. Free no-op when ON (default).
    _phase_autofix_mode_reminder()

    # Phase 1.56: Tier 2 guarded action — branch-protection baseline applier.
    # No-op unless guard_mode_enabled AND autofix_enabled AND every safety
    # gate inside the applier passes. Cadence-throttled (default 6 h).
    _phase_guard_branch_protection()

    # Phase 1.6: plugin-reload signal — emit [janitor-reload] once when any updater
    # (the daemon's targeted requests-consumer, version-update, fleet sweep) reports
    # a real version change. The cron prompt's silent-execute clause runs /reload-plugins.
    _phase_plugin_reload()

    # Phase 1.62: standalone-skills reload signal — emit [janitor-reload-skills]
    # once when /janitor-global-reload-skills bumped the skills-reload generation.
    # The cron prompt's silent-execute clause runs /janitor-reload-skills, which
    # types /reload-skills into this pane (reloads NON-plugin skills/commands).
    _phase_skills_reload()

    # Phase 1.63: the iTerm Automation (TCC) alarm. The daemon stamped a flag because
    # it can see iTerm running but cannot enumerate its sessions — so it has been
    # skipping every frozen iTerm instance in silence. Say it ONCE, out loud, with the
    # exact remedy; the daemon's own log reaches nobody.
    _phase_iterm_automation_alarm()

    # Phase 1.64: C4 bad-self-update auto-rollback. When the global-state spawn
    # breaker shows the daemon is crash-looping (a bad new version that won't stay
    # alive) AND a strictly-older runnable version exists, quarantine the newest so
    # the dispatcher-stub's C3 quarantine-skip rolls back to the known-good one on
    # the next fire. FAIL-OPEN: never fires for a healthy update (the breaker never
    # trips), never quarantines without a fallback; defensively wrapped. Precedes
    # the daemon-restart phase so the quarantine is in place first.
    _phase_crash_loop_rollback()

    # Phase 1.65: daemon staleness — if the running daemon's script path
    # doesn't match the current cache version, SIGTERM it so Phase 1.7 can
    # lazy-spawn a fresh one. Must precede ensure_daemon_running for the
    # respawn to happen this fire instead of next.
    _phase_daemon_restart_if_stale()

    # Phase 1.7: lazy-spawn the global janitor daemon (issue #7 fix). Cheap
    # no-op when the daemon is already alive; otherwise spawns it detached.
    # The daemon owns every machine-global auto-update task (marketplace
    # refresh, user-scope plugin updates), replacing the per-session pile-up
    # the pre-daemon design produced. Wrapped defensively so a global-state
    # filesystem error never crashes the heartbeat.
    try:
        gs.ensure_daemon_running()
    except Exception as exc:  # noqa: BLE001
        state.log_line("dispatch", f"ensure_daemon_running failed: {exc}")

    # Phase 1.9: a real summary that landed after a resume fired on a template handoff.
    _phase_late_summary_drift()

    # Phase 2: drift detectors. Inside a harness agent (#J thin mode) the roster is
    # filtered to the workdir-scoped subset — see _NON_HARNESS_DETECTORS.
    in_harness = state.in_ai_maestro_agent_env()
    # THE HOST-PRESSURE GATE (TRDD-C8SALZOO). The ORDER is load-bearing
    # (finding 11a): the DUE CHECK COMES FIRST, and only then the gate — a
    # detector that was never going to run is not "deferred", it simply was
    # not due. The gate's own decision lives in `_run_one_detector`, which is
    # the loop's body.
    #
    # The reading is taken ONCE for this fire, and only when a heavy detector
    # that WOULD ACTUALLY RUN in it exists (finding 19).
    fire_pressure = _fire_pressure_reading(_DETECTORS, in_harness)
    deferred_this_fire: list[str] = []
    for name, default_interval, env_var in _DETECTORS:
        if (
            _run_one_detector(
                name,
                default_interval,
                env_var,
                in_harness=in_harness,
                fire_pressure=fire_pressure,
                cooldown_active=cooldown_active,
            )
            == _VERDICT_DEFERRED
        ):
            deferred_this_fire.append(name)
    # THE ONCE-PER-EPISODE LINE (finding 11b) — and the episode's close.
    _pressure_announce_episode(deferred_this_fire, fire_pressure)

    # D5 (TRDD-82JRK0CY): the terminal full-mode no-action exit. Emit [janitor-quiet]
    # iff no action marker fired this fire (detector drift lines do NOT count as an
    # action — quiet means "no ACTION this fire", not "nothing to surface", so it may
    # coexist with drift). Placed AFTER the detector roster so a fire that only surfaced
    # drift still gets the explicit quiet token.
    _emit_quiet_if_idle()
    state.rotate_log_if_big("dispatch")
    return 0


if __name__ == "__main__":
    sys.exit(main())
