"""Shared janitor self-update helpers — used by the daemon's
`task_version_update` (the auto-update branch) and the per-session
`version-update` detector (the read-only detection branch).

Per TRDD-be2efa56 §9 follow-up: the auto-update branch moved into the
daemon so every Claude Code session that arms the janitor benefits from
a single global writer. The detector keeps emitting drift lines only —
no `claude plugin update` calls. This module factors the helpers both
surfaces need so we don't duplicate semver / scope-discovery logic.

Functions:
  - `_semver_tuple(s)` — string → (int, …) for ordering
  - `detect_install_scopes()` — every settings file mentioning the
    janitor's PLUGIN_NAME, in user → local → project order
  - `list_installed_versions(parent)` — semver-shaped subdir names
    of the cache parent, sorted ascending
  - `resolve_latest_published(plugin_root)` — GitHub releases/latest
    tag for the repo declared in the plugin's manifest
  - `attempt_auto_update(log_writer)` — best-effort `claude plugin
    marketplace update` + per-scope `claude plugin update`; True iff
    at least one scope finished successfully. Designed so both the
    daemon (logs into daemon-version-update.log inside the resolved global-state dir — see
    global_state_dir(); by default the plugin DATA dir) and
    the detector (logs into <project>/.janitor/logs/version-update.log)
    can supply their own write-line callable.
  - `do_auto_update_if_needed(plugin_root, log_writer)` — the wrapper
    the daemon task calls: reads cache state, compares to GitHub
    latest, runs `attempt_auto_update` when behind. Returns
    (updated_bool, new_latest_installed_or_empty, latest_published_or_empty).
    The third element is the SAME `resolve_latest_published` call this
    function already makes internally — callers thread it into
    `certify_newest_if_clean` (TRDD-ZM5LZ24Y F1) instead of resolving it
    a second time, so the periodic re-pin gate costs no extra network call.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import janitor_integrity  # crash-safe DATA-dir read/write (backup_and_write / read_or_restore)
import janitor_self_integrity  # the DATA-dir HMAC key (load_or_create_key)
from exe_path import exe  # noqa: E402

PLUGIN_NAME = "ai-maestro-janitor"
MARKETPLACE_NAME = "ai-maestro-plugins"

# C3 (TRDD-T198DT1W) — the janitor's FIXED persistent DATA dir, hard-coded the
# SAME way launchd_keepalive._DATA_DIR and the arm skill resolve it. It is
# resolved by this explicit path, NOT via ${CLAUDE_PLUGIN_DATA} — that env var
# points at whichever plugin owns the running turn (wrong in the detached,
# session-less daemon that writes the pin). Overridable via JANITOR_DATA_DIR for
# tests so no test touches the real ~/.claude tree.
_FIXED_DATA_DIR = (
    Path.home() / ".claude" / "plugins" / "data" / "ai-maestro-janitor-ai-maestro-plugins"
)
# Sub-namespace under DATA for the C3 trust-anchor files (outside the cache).
_INTEGRITY_SUBDIR = "integrity"
_LAST_GOOD_NAME = "last-good.json"
_QUARANTINE_NAME = "quarantine.json"
# The version's shipped manifest, relative to its cache dir (the C2 shape).
_MANIFEST_REL = Path(".integrity") / "manifest-sha256.json"

_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_GH_REPO_RE = re.compile(r"^https?://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$")

# Ceiling for the F1 provenance call (`gh api …/releases/latest`). TRDD-ZM5LZ24Y.
#
# WAS 5 s, and that was too tight by a factor nobody had measured. Measured on THIS host,
# idle, five consecutive calls: 0.45 / 0.53 / 0.56 / 0.37 / 0.39 s — median ~0.45 s. So 5 s
# expires only when the box is ~11x slower than idle, which is not exotic here: the same
# machine ran its own test suite in 145 s and 595 s on the same day.
#
# The asymmetry decides the number, and it is stark. Too GENEROUS costs a few seconds on a
# periodic daemon fire that already takes ~116 s and has nobody waiting on it. Too TIGHT
# fails the provenance gate closed, which leaves the C3 trust anchor pinned to a version from
# 2026-07-21 — a month of a security anchor naming the wrong release, which is exactly what
# TRDD-ZM5LZ24Y measured. 30 s is ~66x the median: it absorbs the contention regime that
# actually occurs here, and is still small beside the fire it runs inside.
#
# NOT `state.timeout_scale()` — that knob is 1.0 in production and the daemon IS production,
# so scaling would change nothing where the failure happens (TRDD-7NSRD8OV, category B).
GH_PROVENANCE_TIMEOUT_S = float(os.environ.get("JANITOR_GH_PROVENANCE_TIMEOUT_S", "30"))

# One retry, after a short pause, on a TIMEOUT or a non-zero exit — both are the
# transient-contention shape (a stalled network stack, a momentarily-rate-limited API),
# not a structural failure like a missing binary or a repo with no releases, which retrying
# cannot fix and which fail on the first attempt (see resolve_latest_published). 2 s is long
# enough to clear a momentary stall without doubling a 30 s ceiling into a minute-long fire.
GH_PROVENANCE_RETRY_PAUSE_S = float(os.environ.get("JANITOR_GH_PROVENANCE_RETRY_PAUSE_S", "2"))


def _semver_tuple(s: str) -> tuple[int, ...]:
    """Convert '0.4.0' to (0, 4, 0) for ordering. Returns (-1,) on bad input."""
    if not _SEMVER_RE.match(s):
        return (-1,)
    return tuple(int(p) for p in s.split("."))


def parse_semver(s: str) -> tuple[int, ...]:
    """Public semver-ordering helper: '0.31.0' → (0, 31, 0), or (-1,) on
    non-semver input (which sorts lowest). A thin public alias of the
    module-internal ``_semver_tuple`` so other lib modules (e.g. the
    daemon-recency gate in global_state) reuse ONE semver parser instead of
    hand-rolling their own — keeping a single source of truth for version
    ordering across the janitor."""
    return _semver_tuple(s)


def should_request_prompt_update(
    installed: str, published: str, auto: bool, trigger_enabled: bool,
) -> bool:
    """True iff the version-update detector should RAISE the release-triggered self-update
    request (TRDD-Y9KM5RCJ): auto-update (`auto`) AND the release-trigger opt-in
    (`trigger_enabled`) are BOTH on, AND the plugin cache (`installed`) is strictly behind
    the latest published release (`published`). Pure — no I/O; the detector's single
    testable decision point. When False the detector either shows the manual nudge (auto
    off) or stays silent (already current, or the trigger opt-in is off)."""
    if not (auto and trigger_enabled):
        return False
    if not (installed and published):
        return False
    return _semver_tuple(installed) < _semver_tuple(published)


def should_emit_floor_line(
    *, server_owns_chore: bool, newer_available: bool, flag_present: bool,
) -> bool:
    """True iff the janitor must SAY OUT LOUD that this update is riding the 4 h
    unconditional cadence floor rather than the <=15 min flag path (TRDD-A70YJLXN box 3).

    That degradation happens exactly when the ai-maestro server has claimed the
    `version-update` chore (so the daemon's own fast consumer never runs,
    `daemon.py::_task_yielded_to_server`), a newer release is actually detected, and
    `version-update-requested.flag` is NOT present — i.e. nobody (this detector or an
    external writer) has raised the fast-path request, so the server's own 4 h absorbed
    beat is the only thing that will pick it up. A present flag means the <=15 min poll
    is engaged and there is nothing new to say. Pure — no I/O."""
    return server_owns_chore and newer_available and not flag_present


def registry_path() -> Path:
    """Claude Code's authoritative plugin-install registry."""
    return Path.home() / ".claude" / "plugins" / "installed_plugins.json"


def registry_install_records() -> list[dict]:
    """Every install record the CLI itself obeys, or [] when unreadable.

    `~/.claude/plugins/installed_plugins.json` maps `<name>@<marketplace>` to a
    LIST of `{scope, version, projectPath, installPath}`. This is what
    `claude plugin update --scope X` consults, so it is the only source that can
    answer "where is this plugin actually installed".

    Fail-open to []: the caller then falls back to the settings heuristic, which
    is weaker but not worse than refusing to run at all.
    """
    try:
        data = json.loads(registry_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    plugins = data.get("plugins") if isinstance(data, dict) else None
    recs = plugins.get(f"{PLUGIN_NAME}@{MARKETPLACE_NAME}") if isinstance(plugins, dict) else None
    return [r for r in recs if isinstance(r, dict)] if isinstance(recs, list) else []


def registered_user_version(records: list[dict]) -> str:
    """The `version` of the USER-scope install record, or "" when there is none.

    TRDD-ADFIO49Q: the plugin CACHE is not proof of an install. publish.py's smoke install
    (and any project-local install) can put the newest release into the shared cache while
    the user-scope install stays on the old version, so "highest cache dir" read as
    "installed" and the update never ran. The registry record is what
    `claude plugin update --scope user` actually obeys.

    User scope ONLY: arm_prepare refuses to arm the janitor at any other scope, and a min
    over every scope would include dead or pinned local entries and keep the check "behind"
    forever (an update request on every heartbeat). Non-semver -> "": `_semver_tuple` maps
    bad input to (-1,), which would read as behind forever. Pure — no I/O."""
    for rec in records:
        if rec.get("scope") == "user":
            version = rec.get("version")
            return version if isinstance(version, str) and _SEMVER_RE.match(version) else ""
    return ""


def update_reference(cache_latest: str, registered_user: str) -> str:
    """The version the update check compares against GitHub: the user-scope registry
    version when known, else the cache's highest version (TRDD-ADFIO49Q). Pure."""
    return registered_user or cache_latest


def update_succeeded(
    *, user_before: str, user_after: str, cache_before: str, cache_after: str,
) -> bool:
    """True iff an `attempt_auto_update` that reported success really advanced something.

    With a user-scope record (`user_before` set) only the registry advancing counts: the
    cache may already hold the newest release before the update (TRDD-ADFIO49Q), so a
    cache that did not move proves nothing. Without a user record the cache advancing is
    the only signal (the pre-ADFIO49Q rule). Pure — no I/O."""
    if user_before:
        return bool(user_after) and _semver_tuple(user_after) > _semver_tuple(user_before)
    return cache_after != cache_before


def detect_install_scopes() -> list[str]:
    """Return every scope where the plugin is actually INSTALLED.

    Reads the registry first, because that is what the CLI obeys. The old
    settings-only heuristic reported `user` on a host whose four installs were
    all `local`, so every self-update ran `--scope user` and died with
    "not installed at scope user" — silently, for six releases (janitor#147).

    Two things made that inevitable and both are fixed by asking the registry:
      * `enabledPlugins` records ENABLEMENT, not installation. They are
        independent, and a bare substring match over the whole settings file
        would equally match a `false` entry or a hook path that names the plugin.
      * local/project scopes were only discoverable under `CLAUDE_PROJECT_DIR`,
        which the DAEMON — the single writer that owns self-update — never has.
        The one path responsible for updating could not see where the plugin
        lived.

    Order is broadest-first (user → local → project) and deduped, so a plugin
    installed in several scopes is updated in each exactly once.
    """
    records = registry_install_records()
    if records:
        seen: set[str] = {
            s for s in (r.get("scope") for r in records) if isinstance(s, str) and s
        }
        # Annotated: inferred from the literal tuple this becomes
        # list[Literal["user","local","project"]], and the unknown-scope append
        # below is a plain str — which mypy rejects only in an environment
        # without this project's venv (i.e. CI's, and CPV's preflight).
        ordered: list[str] = [s for s in ("user", "local", "project") if s in seen]
        # An unknown scope name is still a real install; keep it rather than
        # silently dropping an install we would then never update.
        ordered += sorted(s for s in seen if s not in ("user", "local", "project"))
        if ordered:
            return ordered

    # Fallback: the pre-registry heuristic, for a host whose registry is absent
    # or unreadable. Kept deliberately — a weaker answer beats no self-update.
    scopes: list[str] = []

    # User scope.
    f = Path.home() / ".claude" / "settings.json"
    if f.is_file():
        try:
            if PLUGIN_NAME in f.read_text():
                scopes.append("user")
        except OSError:
            pass

    # Local + project scopes (project root from CLAUDE_PROJECT_DIR or git).
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR", "")
    if project_dir:
        for scope, rel in [
            ("local", ".claude/settings.local.json"),
            ("project", ".claude/settings.json"),
        ]:
            f = Path(project_dir) / rel
            if f.is_file():
                try:
                    if PLUGIN_NAME in f.read_text():
                        scopes.append(scope)
                except OSError:
                    pass
    return scopes


def list_installed_versions(parent: Path) -> list[str]:
    """Semver-shaped subdir names of `parent`, sorted ascending."""
    if not parent.is_dir():
        return []
    versions = [
        d.name for d in parent.iterdir()
        if d.is_dir() and _SEMVER_RE.match(d.name)
    ]
    return sorted(versions, key=_semver_tuple)


def resolve_cache_parent(plugin_root: Path) -> Path:
    """The dir whose children are the cached `<version>` dirs.

    `plugin_root` is NORMALLY a cache version dir
    (`…/plugins/cache/<marketplace>/<plugin>/<version>`), whose parent IS the
    version list — the shape every consumer here documents. But the daemon also
    runs from the STAGED DATA closure (`…/plugins/data/<plugin-slug>/scripts/
    daemon.py` → `plugin_root` = the DATA dir), where `plugin_root.parent` is
    `~/.claude/plugins/data` — zero semver-shaped children — and every consumer
    silently no-ops FOREVER: `do_auto_update_if_needed` early-returns on an empty
    version list (so the daemon never self-updates) and `certify_newest_if_clean`
    hits its one silent `return None` (so the C3 pin never advances). Measured
    live (TRDD-ZM5LZ24Y): the pin sat at 0.59.0 for a month while the daemon's
    version-update fired on cadence, logging nothing — the fail-open path has no
    log line by contract, which is why this had to be found by re-running the
    walk out-of-band rather than from any log.

    Prefer `plugin_root.parent` only when it actually lists installed versions;
    otherwise fall back to the canonical user-scope cache path — the same root
    `dispatcher-stub.py` hardcodes as its version walk (kept in lockstep by the
    test suite, not by an import: the stub is a standalone artifact in the DATA
    dir and cannot share a constant).
    """
    parent = plugin_root.parent
    if list_installed_versions(parent):
        return parent
    return (
        Path.home() / ".claude" / "plugins" / "cache"
        / "ai-maestro-plugins" / "ai-maestro-janitor"
    )


def resolve_latest_published(
    plugin_root: Path, *, on_failure: Callable[[str], None] | None = None
) -> str | None:
    """GitHub releases/latest tag for the repo declared in plugin.json.

    Returns the tag stripped of any leading `v`, or None on any failure
    (no manifest, missing repository URL, `gh` unavailable, network
    error, no published releases yet).

    `on_failure(reason)` (TRDD-ZM5LZ24Y) receives ONE line naming WHICH of those it
    was. Added because the C3 decline that stalled that card for a week read
    `F1 provenance could not be resolved this fire (offline / no gh / no releases)`
    — three different causes collapsed into one string, with three different fixes.
    Measured 2026-08-21: the daemon declined at 00:37 while the same call from a
    shell returned `3.3.26` happily, and nothing recorded which branch refused. The
    TIMEOUT is reported separately from a general OSError precisely because a
    `GH_PROVENANCE_TIMEOUT_S`-second (30 s default) ceiling on a contended box and
    a missing binary need opposite responses.

    Still silent by DEFAULT — the caller decides whether to log.
    """
    def _fail(reason: str) -> None:
        if on_failure is not None:
            on_failure(reason)

    plugin_json = plugin_root / ".claude-plugin" / "plugin.json"
    if not plugin_json.is_file():
        # Staged-closure runtime (TRDD-ZM5LZ24Y): the DATA dir stages scripts
        # only — no `.claude-plugin/plugin.json` — so the F1 provenance tag was
        # unresolvable on every daemon fire, failing certification closed even
        # after the cache-parent fix below. Read it from the newest CACHED
        # version instead: same plugin, same repository field, and the cache is
        # the artifact this whole module reasons about anyway.
        cache_parent = resolve_cache_parent(plugin_root)
        installed = list_installed_versions(cache_parent)
        if installed:
            plugin_json = (
                cache_parent / installed[-1] / ".claude-plugin" / "plugin.json"
            )
    if not plugin_json.is_file():
        _fail("no .claude-plugin/plugin.json in the plugin root or the newest cached version")
        return None
    try:
        with plugin_json.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        _fail(f"plugin.json unreadable ({exc})")
        return None
    repo_url = str(data.get("repository", "") or "")
    m = _GH_REPO_RE.match(repo_url)
    if not m:
        _fail(f"plugin.json names no GitHub repository url (got {repo_url!r})")
        return None
    slug = m.group(1)

    if shutil.which("gh") is None:
        # A DETACHED daemon does not necessarily inherit the PATH a login shell has
        # (`gh` is typically /opt/homebrew/bin/gh), so this branch is a live suspect
        # whenever the pin is stale — and it needs a PATH fix, not a longer timeout.
        _fail("gh is not on PATH for this process")
        return None
    cmd = ["gh", "api", f"repos/{slug}/releases/latest", "--jq", ".tag_name"]
    # ONE retry after a short pause, on a TIMEOUT or a non-zero `gh` exit only — both are
    # the transient-contention shape a retry can actually fix (2026-08-21 measured a daemon
    # decline while a shell call moments later succeeded). A missing binary or an unparseable
    # manifest is structural and returns above, on the first attempt, without wasting a retry.
    timed_out = False
    last_returncode: int | None = None
    last_tail: str = ""
    proc: subprocess.CompletedProcess[str] | None = None
    for attempt in range(2):
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=GH_PROVENANCE_TIMEOUT_S, check=False,
            )
        except subprocess.TimeoutExpired:
            timed_out = True
            proc = None
        except (OSError, subprocess.SubprocessError) as exc:
            _fail(f"gh api did not run ({exc})")
            return None
        else:
            timed_out = False
            if proc.returncode == 0:
                break
            last_returncode = proc.returncode
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()
            last_tail = tail[-1][:120] if tail else ""
        if attempt == 0:
            time.sleep(GH_PROVENANCE_RETRY_PAUSE_S)
    if timed_out:
        # Reported apart from the OSError below ON PURPOSE: this ceiling is hardcoded
        # here, outside `state.run_subprocess`, so the suite's timeout knob cannot
        # reach it AND `timeout_scale()` is 1.0 in production anyway — the daemon IS
        # production. If this is what refuses, the answer is a bigger ceiling or a
        # retry, never a scale (TRDD-ZM5LZ24Y, category B of TRDD-7NSRD8OV).
        _fail(f"gh api timed out after {GH_PROVENANCE_TIMEOUT_S:g}s (2 attempts)")
        return None
    # why: explicit raise, not assert: the check must survive python -O
    if proc is None:
        raise AssertionError("every non-timeout path above set proc, but proc is None")
    if proc.returncode != 0:
        _fail(
            f"gh api exited {last_returncode} (2 attempts)"
            + (f": {last_tail}" if last_tail else "")
        )
        return None
    tag = (proc.stdout or "").strip()
    if not tag:
        _fail(f"{slug} has no published releases yet")
        return None
    return tag[1:] if tag.startswith("v") else tag


def attempt_auto_update(log_writer: Callable[[str], None],
                        update_log_path: Path | None = None) -> bool:
    """Refresh marketplace + run `claude plugin update` per scope.

    `log_writer(msg)` is the caller's log sink (daemon → daemon-version-update.log,
    detector → version-update.log). `update_log_path` is where the
    `claude` subprocess's stdout/stderr is appended; when None, output
    is discarded. Returns True iff at least one scope completed rc=0;
    silent on transient failures so the next cycle can retry.
    """
    if shutil.which("claude") is None:
        log_writer("auto-update: claude CLI not in PATH — falling back to manual nudge")
        return False

    log_writer(f"auto-update: refreshing marketplace '{MARKETPLACE_NAME}'")
    if update_log_path is not None:
        with update_log_path.open("a", encoding="utf-8") as logf:
            proc = subprocess.run(
                [exe("claude"), "plugin", "marketplace", "update", MARKETPLACE_NAME],
                stdout=logf, stderr=subprocess.STDOUT,
                timeout=30, check=False,
            )
    else:
        proc = subprocess.run(
            [exe("claude"), "plugin", "marketplace", "update", MARKETPLACE_NAME],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=30, check=False,
        )
    if proc.returncode != 0:
        log_writer("auto-update: marketplace refresh failed")
        return False

    scopes = detect_install_scopes()
    log_writer(f"auto-update: detected install scopes={scopes or '[none]'}")

    targets: list[list[str]] = []
    base_cmd = ["claude", "plugin", "update", f"{PLUGIN_NAME}@{MARKETPLACE_NAME}"]
    if scopes:
        for scope in scopes:
            targets.append(base_cmd + ["--scope", scope])
    else:
        # NEVER run a scope-less `claude plugin update`. Without --scope the CLI
        # INFERS the scope, which can silently MIGRATE the plugin between scopes
        # (e.g. local→user) — the exact accident the scope invariant forbids. If
        # the install scope can't be detected, SKIP the self-update (leave
        # `targets` empty → the `not any_success` guard below returns False)
        # rather than guess; the user updates manually with the exact --scope.
        log_writer(
            f"auto-update: could not detect any install scope for "
            f"{PLUGIN_NAME}@{MARKETPLACE_NAME} — SKIPPING self-update "
            "(refusing a scope-less `claude plugin update`; update manually "
            "with the exact --scope it was installed at)."
        )

    any_success = False
    for cmd in targets:
        log_writer(f"auto-update: {' '.join(cmd)}")
        try:
            if update_log_path is not None:
                with update_log_path.open("a", encoding="utf-8") as logf:
                    proc = subprocess.run(
                        cmd, stdout=logf, stderr=subprocess.STDOUT,
                        timeout=120, check=False,
                    )
            else:
                proc = subprocess.run(
                    cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=120, check=False,
                )
        except subprocess.TimeoutExpired:
            log_writer(f"auto-update: plugin update timed out ({' '.join(cmd[-2:])})")
            continue
        if proc.returncode != 0:
            log_writer(
                f"auto-update: plugin update failed (rc={proc.returncode}, "
                f"cmd={' '.join(cmd[-2:])})",
            )
            continue
        any_success = True

    if not any_success:
        return False

    log_writer("auto-update: success")
    return True


def do_auto_update_if_needed(plugin_root: Path,
                             log_writer: Callable[[str], None],
                             update_log_path: Path | None = None,
                             on_attempt_failed: Callable[[str], None] | None = None,
                             ) -> tuple[bool, str, str]:
    """Run the cache-vs-GitHub check + auto-update in one go.

    `plugin_root` is the current `<plugin>/<version>/` dir; its parent
    is the cache root we list versions from. Returns
    `(updated_bool, latest_installed_after, latest_published)` — the
    latest installed version on disk AFTER the attempt (so callers can
    compare against pre-state to decide whether to fire reload signals),
    plus the GitHub `releases/latest` tag this call already resolved
    (empty string when unresolvable — offline, no `gh`, no releases yet).

    The third element exists so `task_version_update` (TRDD-ZM5LZ24Y F1)
    can thread the ALREADY-FETCHED tag into `certify_newest_if_clean`'s
    provenance gate without a second `gh api` call per fire — this
    function calls `resolve_latest_published` exactly once, unconditionally,
    on every invocation, regardless of which branch below returns.

    Designed for the daemon: it's safe to call every cadence, silent
    when nothing's behind, conservative on every failure mode.

    `on_attempt_failed(reason)` fires ONLY when an update was ATTEMPTED and did
    not advance (CLI failure, or success reported with no registry/cache move).
    It never fires on "nothing behind" or "published unresolved". WHY
    (TRDD-2L6723F2): the (False, ...) return cannot tell those apart, so the
    daemon counted 262 no-advance runs as successes and never backed off.
    """
    # NOT `plugin_root.parent`: under the staged DATA closure that parent holds
    # no version dirs and this function early-returns forever (TRDD-ZM5LZ24Y).
    cache_parent = resolve_cache_parent(plugin_root)
    installed = list_installed_versions(cache_parent)
    latest_installed = installed[-1] if installed else ""

    # The reason goes to the CALLER's log sink (daemon → daemon-version-update.log), so a stale C3
    # anchor now names its own cause on the fire that produced it instead of being
    # reconstructed a week later from three candidate theories (TRDD-ZM5LZ24Y).
    latest_published = resolve_latest_published(
        plugin_root,
        on_failure=lambda why: log_writer(f"F1 provenance unresolved: {why}"),
    ) or ""
    if not latest_published or not latest_installed:
        return (False, latest_installed, latest_published)
    # TRDD-ADFIO49Q: compare GitHub against the USER-scope registry version, not the cache's
    # highest dir — a publish smoke install put 3.9.5 in the cache while user scope stayed
    # 3.9.4, so the cache-only check read "current" and the update never ran. Falls back to
    # the cache when there is no user record (nothing else to compare against).
    user_before = registered_user_version(registry_install_records())
    ref = update_reference(latest_installed, user_before)
    if latest_published == ref:
        return (False, latest_installed, latest_published)
    if _semver_tuple(ref) >= _semver_tuple(latest_published):
        # Installed is at or ahead of GitHub — pre-release / dev install. Silent.
        return (False, latest_installed, latest_published)

    if not attempt_auto_update(log_writer, update_log_path):
        if on_attempt_failed is not None:
            on_attempt_failed("auto-update attempt failed (refresh or plugin update)")
        return (False, latest_installed, latest_published)

    # Re-check that something really advanced; if not, treat as failure (the `claude` CLI
    # may have reported success without installing). With a user record the registry must
    # advance — the cache may already have held the newest release (TRDD-ADFIO49Q).
    refreshed = list_installed_versions(cache_parent)
    new_latest = refreshed[-1] if refreshed else latest_installed
    user_after = registered_user_version(registry_install_records())
    if not update_succeeded(
        user_before=user_before, user_after=user_after,
        cache_before=latest_installed, cache_after=new_latest,
    ):
        msg = (
            "auto-update reported success but the user-scope registry and the cache "
            "version did not advance — treating as failure"
        )
        log_writer(msg)
        if on_attempt_failed is not None:
            on_attempt_failed(msg)
        return (False, latest_installed, latest_published)
    # Returned version stays the highest CACHE dir: the C3 pin path needs a real directory.
    return (True, new_latest, latest_published)


def raise_if_attempt_failed(reasons: list[str]) -> None:
    """Raise RuntimeError when `do_auto_update_if_needed` reported a failed attempt.

    WHY (TRDD-2L6723F2): the daemon Task counts a run as failed only when its fn
    raises; a failed attempt must raise so failcount grows and backoff engages."""
    if reasons:
        raise RuntimeError(f"version-update attempt did not advance: {reasons[-1]}")


# Consecutive failures from which a request-flag forced run waits for the Task cadence.
# Must equal the daemon Task backoff threshold (daemon._TASK_BACKOFF_AFTER_FAILS =
# global_state.QUARANTINE_AFTER_FAILS = 3); a test pins the two together.
FORCED_RUN_BACKOFF_AFTER_FAILS = 3


def forced_run_blocked_by_backoff(failcount: int, until_due: int) -> bool:
    """True when a request-flag forced run must be skipped (TRDD-2L6723F2).

    A session detector re-raises the request flag every ~5 min while the cache is
    behind; forcing a run past the cadence each time defeats the failcount backoff.
    WHY the threshold is FORCED_RUN_BACKOFF_AFTER_FAILS (3) and not 1: the Task
    backoff penalty is 0 below 3 consecutive failures, so `until_due` is then the
    full 6 h interval, and blocking on `failcount > 0` let ONE transient failure
    hold the release-triggered update back for up to 6 h. Below the threshold the
    forced run retries at the detector cadence (~5 min); from the 3rd consecutive
    failure on, the same point where the Task quarantine backoff engages, the run
    waits until the Task itself is due."""
    return failcount >= FORCED_RUN_BACKOFF_AFTER_FAILS and until_due > 0


# ---------------------------------------------------------------------------
# C3 (TRDD-T198DT1W) — pin last-GOOD version + quarantine bad version.
#
# The trust anchor the stub (C2) cross-checks lives HERE, in the persistent
# DATA dir OUTSIDE the version-stamped cache. A malicious cache push can
# rewrite a version's plaintext manifest, but it cannot forge the HMAC of that
# manifest keyed by the DATA-dir `.integrity-key` (it lacks the key) — so the
# pin lets the stub distinguish "this version's manifest is the one the daemon
# certified" from "someone rewrote both the file AND its manifest entry".
#
# The DAEMON (the single global writer) calls `pin_good_version` after a
# self-update lands; it calls `add_quarantine` to mark a proven-bad version.
# The STUB does NOT import these (importing the cache's own verifier to check
# that same cache is circular trust) — it inlines its own stdlib readers and
# recomputes the HMAC independently. These functions are the canonical
# WRITER + the daemon/test-side reader.
#
# CARDINAL RULE — FAIL-OPEN: every reader returns "no opinion" (None / empty
# set) on EVERY uncertainty — no key, no manifest, unreadable / malformed
# state — so the stub's C2-only behavior is preserved whenever C3 cannot PROVE
# anything. Only an explicit, completed mismatch ever diverts the boot path.
# ---------------------------------------------------------------------------


def _data_dir() -> Path | None:
    """The FIXED DATA dir (overridable via JANITOR_DATA_DIR for tests), or None
    only if HOME itself is unresolvable (it never is in practice)."""
    override = os.environ.get("JANITOR_DATA_DIR", "").strip()
    if override:
        return Path(override)
    return _FIXED_DATA_DIR


def _integrity_dir() -> Path | None:
    base = _data_dir()
    return None if base is None else base / _INTEGRITY_SUBDIR


def _load_key() -> bytes | None:
    """The DATA-dir HMAC key, minted on first use by janitor_self_integrity.
    Returns None when no DATA dir is resolvable (→ the pin can't be computed,
    so C3 is a no-op and the stub stays C2-only)."""
    return janitor_self_integrity.load_or_create_key(_data_dir())


def manifest_hmac(version_dir: Path, *, key: bytes | None) -> str | None:
    """HMAC-SHA256(manifest BYTES, key), base64 — the C3 trust anchor for one
    cached version, or None when there is no manifest or no key.

    Hashing the raw manifest BYTES (not a re-parse) means the stub can recompute
    this from the exact on-disk file with stdlib only and `hmac.compare_digest`
    the two, with no JSON-canonicalisation ambiguity. A version that shipped no
    manifest (older releases) yields None — it simply isn't pinnable; the stub
    then treats it as the C2 no-manifest fail-open case."""
    if key is None:
        return None
    manifest_path = version_dir / _MANIFEST_REL
    try:
        raw = manifest_path.read_bytes()
    except OSError:
        return None
    return base64.b64encode(hmac.new(key, raw, hashlib.sha256).digest()).decode("ascii")


def read_last_good() -> dict | None:
    """The pinned last-GOOD record ``{"version": str, "manifest_hmac": str}``,
    crash-recovered from its .bak mirror if the primary is torn, or None on any
    uncertainty (no pin yet / unreadable / malformed / missing fields).

    FAIL-OPEN: a None here means the stub has no pin to cross-check and falls
    back to its C2-only (accidental-corruption) gate — never a block."""
    idir = _integrity_dir()
    if idir is None:
        return None
    raw = janitor_integrity.read_or_restore(idir / _LAST_GOOD_NAME)
    if raw is None:
        return None
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(obj, dict):
        return None
    version = obj.get("version")
    mac = obj.get("manifest_hmac")
    if not isinstance(version, str) or not version:
        return None
    if not isinstance(mac, str) or not mac:
        return None
    return {"version": version, "manifest_hmac": mac}


def pin_good_version(version_dir: Path, version: str) -> bool:
    """Certify ``version`` as the last-GOOD version: compute its manifest HMAC
    with the DATA-dir key and persist ``{version, manifest_hmac}`` crash-safely.

    Returns False (a NO-OP, never a partial pin) when the version has no
    manifest or no key is available — there is nothing to anchor, so the pin is
    left untouched and the stub stays C2-only for it. The daemon calls this
    after a self-update lands and the new version has run (its manifest is the
    one we certify)."""
    key = _load_key()
    if key is None:
        return False
    mac = manifest_hmac(version_dir, key=key)
    if mac is None:
        return False  # no manifest → not pinnable; never write a keyless/empty pin
    idir = _integrity_dir()
    if idir is None:
        return False
    blob = json.dumps(
        {"version": version, "manifest_hmac": mac}, sort_keys=True
    ).encode("utf-8")
    try:
        janitor_integrity.backup_and_write(idir / _LAST_GOOD_NAME, blob)
    except OSError:
        return False
    return True


def certify_newest_if_clean(
    cache_parent: Path, published: str | None = None, *, force: bool = False,
    log: Callable[[str], None] | None = None,
) -> str | None:
    """Best-effort C3 self-heal on the PERIODIC path (TRDD-ZM5LZ24Y).

    ROOT CAUSE this closes: `pin_good_version`'s only prior caller lived
    inside `daemon.py`'s `if updated:` branch, so the pin advanced ONLY
    when the daemon itself performed a self-update. A version installed
    by any other route — most importantly a human/agent running
    `claude plugin update <plugin>@<marketplace> --scope user` (which this
    project's own CLAUDE.md now instructs on every CI pass) — was NEVER
    certified, so C3 went silently "no opinion" forever. The daemon's
    `task_version_update` MUST call this unconditionally on every fire
    (not just when `updated` is True) so the newest CACHED version gets
    a chance to be certified regardless of who put it there.

    C2 is NOT weakened or bypassed: this only pins a version whose shipped
    manifest verifies byte-for-byte clean (empty mutated/missing/extra) —
    the exact same `verify_manifest` check the janitor-self-integrity
    detector runs. A version that fails C2 is NEVER pinned.

    IT CERTIFIES THE VERSION THE STUB WOULD ACTUALLY EXEC, which is NOT
    simply the newest on disk. The stub walks newest-first and skips any
    version that is unrunnable (no `scripts/dispatch.py`), quarantined, or
    C2-dirty; this walk mirrors that predicate exactly. Certifying anything
    else is not merely useless but ACTIVELY HARMFUL — see the quarantine
    comment in the loop.

    FAIL-OPEN throughout: no cached versions, an already-current pin, a
    missing manifest, or any verify exception is a silent no-op — never a
    crash, never a partial/false pin. Mirrors `pin_good_version`'s own
    contract.

    F1 PROVENANCE GATE (TRDD-ZM5LZ24Y, owner-directed 2026-08-14): `published`
    is the GitHub `releases/latest` tag the CALLER already resolved this fire
    (via `do_auto_update_if_needed`'s third return value — NEVER re-resolve it
    here, that would add a second `gh api` call per heartbeat). The candidate
    this function would otherwise certify (clean + runnable + non-quarantined,
    i.e. exactly the version the stub would exec) is pinned ONLY when it
    equals `published`. When `published` is None/empty (offline, no `gh`, no
    releases yet) the gate FAILS CLOSED: certification is skipped entirely and
    the EXISTING pin is left untouched — this never rejects a version, never
    blocks a heartbeat, and never deletes an anchor; it only means the anchor
    does not ADVANCE on a fire where the release channel could not be
    consulted. This is a real strengthening over "trust whatever is newest on
    disk": first trust now requires the release channel to agree, not merely
    local cache write access. The already-pinned short-circuit below runs
    BEFORE this gate (a steady-state fire that already matches costs nothing
    and needs no tag at all).

    F2 MANUAL OVERRIDE (`force=True`, TRDD-ZM5LZ24Y): the ONLY way to skip the
    F1 gate — reserved for `/janitor-repin-integrity`, the human-invoked escape
    hatch. It does NOT re-derive a second notion of "the version we trust": the
    candidate still has to pass every OTHER predicate in this function
    (runnable, non-quarantined, C2-clean) unchanged. The daemon's own periodic
    call NEVER sets this; only a human running the command deliberately IS the
    provenance F1 would otherwise require from the release channel.

    `log` (optional) receives ONE line naming WHICH predicate refused when this
    function declines to pin. Added after a soak could not close TRDD-ZM5LZ24Y:
    the anchor was stale, a janitor-owned `version-update` fire had demonstrably
    run, and the pin still had not advanced — but every decline path here is a
    bare `continue`/`return None`, so from outside "no candidate", "C2-dirty" and
    "provenance unconfirmed" are indistinguishable. A fail-open best-effort
    function whose whole failure surface is silent cannot be diagnosed from its
    output, only from instrumentation. The STEADY STATE (pin already correct) is
    deliberately NOT logged — it is the common case and would drown the signal.

    Returns the version string that was newly pinned, or None when there
    was nothing to do (already current / unpinnable / not clean / provenance
    unconfirmed).
    """
    def _say(reason: str) -> None:
        if log is not None:
            log(reason)

    installed = list_installed_versions(cache_parent)
    if not installed:
        return None
    quarantined = read_quarantine()
    pin = read_last_good()
    # Why the NEWEST candidate was refused. Only the newest is recorded: the walk
    # examines every cached version, so logging each would emit a dozen lines per
    # fire, and it is the newest refusal that explains why the anchor is stale.
    declined: str | None = None
    for version in reversed(installed):  # newest-first, mirroring the stub's walk
        version_dir = cache_parent / version
        # (1) RUNNABLE. The stub only ever execs a version that has this entry
        # point, so one without it can never be the version under the anchor.
        if not (version_dir / "scripts" / "dispatch.py").is_file():
            declined = declined or f"{version}: not runnable (no scripts/dispatch.py)"
            continue
        # (2) NOT QUARANTINED. Certifying a quarantined version is not merely
        # useless, it is ACTIVELY HARMFUL and self-perpetuating: the stub SKIPS a
        # quarantined version and walks down to an older one, so pinning it
        # OVERWRITES the anchor of the version that actually runs — and the
        # `pin == version` short-circuit below would then no-op on every later
        # fire, permanently recreating the stale-pin state this whole function
        # exists to cure. The self-heal would become the disease.
        if version in quarantined:
            declined = declined or f"{version}: quarantined"
            continue
        # (3) C2 CLEAN — unchanged and never weakened.
        manifest_path = version_dir / _MANIFEST_REL
        if not manifest_path.is_file():
            # unpinnable — same fail-open C2 has for a missing manifest
            declined = declined or f"{version}: no shipped manifest at {_MANIFEST_REL}"
            continue
        try:
            mutated, missing, extra = janitor_self_integrity.verify_manifest(
                version_dir, manifest_path
            )
        except Exception as exc:  # noqa: BLE001 — any verify failure is uncertainty, never a pin
            declined = declined or f"{version}: C2 verify raised {type(exc).__name__}"
            continue
        if mutated or missing or extra:
            # C2 caught a live mismatch — never pin a dirty tree
            declined = declined or (
                f"{version}: C2 dirty (mutated={len(mutated)} missing={len(missing)} "
                f"extra={len(extra)})"
            )
            continue
        # This is the version the stub would exec, so this is what the anchor
        # must name. Already correct ⇒ nothing to do (no tag needed for this
        # steady-state no-op — it costs nothing and confirms nothing new).
        if pin is not None and pin.get("version") == version:
            return None
        # F1 provenance gate: certify only when the release channel names
        # THIS EXACT candidate. Unresolvable/mismatched tag ⇒ fail CLOSED —
        # skip pinning, leave the existing pin untouched. Never falls back to
        # "newest on disk" here; that is precisely the weaker trust F1 closes.
        # `force=True` (F2's manual override) is the ONLY bypass — see the
        # docstring; every predicate ABOVE this line still applies unchanged.
        if not force and (not published or version != published):
            _say(
                f"C3 re-pin declined — {version} is the version the stub would exec and it "
                "is C2-clean, but F1 provenance " + (
                    "could not be resolved this fire (offline / no gh / no releases)"
                    if not published else f"names {published}"
                ) + "; failing closed, the existing pin is left untouched"
            )
            return None
        if pin_good_version(version_dir, version):
            return version
        _say(f"C3 re-pin declined — {version} passed every gate but pin_good_version failed to write")
        return None
    # nothing on disk is both runnable and trustworthy — no opinion
    if declined is not None:
        _say(f"C3 re-pin declined — no cached version is runnable AND trustworthy; newest refusal: {declined}")
    return None


def read_quarantine() -> set[str]:
    """The set of quarantined (proven-bad) version strings, or an EMPTY set on
    any uncertainty (no file / unreadable / malformed).

    FAIL-OPEN is doubly important here: a corrupt quarantine file must NEVER be
    interpreted as "skip everything" — an empty set means the stub skips
    nothing, exactly as if no quarantine existed."""
    idir = _integrity_dir()
    if idir is None:
        return set()
    raw = janitor_integrity.read_or_restore(idir / _QUARANTINE_NAME)
    if raw is None:
        return set()
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return set()
    if not isinstance(obj, dict):
        return set()
    versions = obj.get("versions")
    if not isinstance(versions, list):
        return set()
    return {v for v in versions if isinstance(v, str) and v}


def add_quarantine(version: str, reason: str = "") -> bool:
    """Record ``version`` as proven-bad so the stub skips it fast on later
    fires. Unions with the existing set (never replaces), idempotent, written
    crash-safely. Returns False only on a DATA-dir / I/O failure."""
    idir = _integrity_dir()
    if idir is None:
        return False
    current = read_quarantine()
    current.add(version)
    blob = json.dumps(
        {"versions": sorted(current), "last_reason": reason}, sort_keys=True
    ).encode("utf-8")
    try:
        janitor_integrity.backup_and_write(idir / _QUARANTINE_NAME, blob)
    except OSError:
        return False
    return True


# ---------------------------------------------------------------------------
# C4 (TRDD-T198DT1W) — bad-self-update auto-rollback DECISION (pure).
#
# C3 (above) ships the CONSUMING half: the dispatcher-stub already SKIPS a
# quarantined version and walks down to the next-older runnable one, with a
# fail-open backstop that runs the newest regardless when nothing is
# acceptable. C4 is the PRODUCER of that quarantine entry: when a self-update
# lands a version whose daemon/heartbeat won't STAY alive (it crash-loops),
# quarantine that newest version so the next stub fire falls back to a
# known-good older version — auto-rollback, no new stub change.
#
# These functions are PURE decisions (no I/O beyond a cache `iterdir`/`is_file`
# probe; they NEVER write the quarantine — the caller does). The crash-loop
# SIGNAL is supplied by the caller (global_state.crash_loop_active); decoupling
# it keeps this testable and keeps the live-system read in one place.
#
# CARDINAL RULE — FAIL-OPEN / ZERO-FALSE-ROLLBACK: a rollback is proposed ONLY
# when (a) the daemon is PROVABLY crash-looping AND (b) a strictly-OLDER runnable
# version exists in the cache to fall back to AND (c) the newest is not already
# quarantined. A HEALTHY update never trips (a) — a healthy daemon spawns once
# and stays alive, so the spawn breaker never fires — so a good version is NEVER
# rolled back. With no older fallback, (b) fails and we propose nothing (the
# stub's own fail-open backstop still runs the newest — a bad heartbeat beats a
# dead one). The decision touches NOTHING until all three hold.
# ---------------------------------------------------------------------------


def older_runnable_version(cache_parent: Path, newest: str) -> str | None:
    """The highest installed version STRICTLY OLDER than ``newest`` whose
    ``scripts/dispatch.py`` exists (a real fallback the stub can run), or None
    when there is no such version.

    This is the fallback-exists guard for the rollback decision: quarantining
    the crash-looping newest is only WORTH doing — and only provably safe — when
    an older runnable version is on disk for the stub to walk down to. Pure: a
    cache `iterdir` + per-candidate `is_file` probe, no mutation."""
    newest_t = _semver_tuple(newest)
    if newest_t == (-1,):
        return None
    candidates = [
        v for v in list_installed_versions(cache_parent)
        if _semver_tuple(v) < newest_t
        and (cache_parent / v / "scripts" / "dispatch.py").is_file()
    ]
    if not candidates:
        return None
    # list_installed_versions is sorted ascending → the last strictly-older
    # candidate is the highest (closest) known-good fallback.
    return candidates[-1]


def plan_crash_loop_rollback(cache_parent: Path, *, crash_loop: bool) -> tuple[str, str] | None:
    """Decide whether to auto-rollback a crash-looping self-update. PURE — it
    quarantines NOTHING; the caller passes the result to ``add_quarantine``.

    Returns ``(bad_version, fallback_version)`` — the NEWEST cached version (the
    one the dying daemon is spawned from) and the older runnable version the stub
    would fall back to — ONLY when ALL hold:
      1. ``crash_loop`` is True (the daemon is PROVABLY dying on start);
      2. a strictly-OLDER runnable version exists (``older_runnable_version``);
      3. the newest is not ALREADY quarantined (idempotent — never re-alert).
    Returns None otherwise (fail-open: no proof, no fallback, or already done →
    do nothing). The newest is recomputed from the cache here so the caller never
    has to identify the bad version itself."""
    if not crash_loop:
        return None  # no proof the daemon is dying → never roll back (fail-open)
    installed = list_installed_versions(cache_parent)
    if not installed:
        return None  # nothing installed to reason about
    newest = installed[-1]
    # Only quarantine a version that is actually RUNNABLE-but-bad; a newest dir
    # with no dispatch.py is already unrunnable and the stub skips it on its own.
    if not (cache_parent / newest / "scripts" / "dispatch.py").is_file():
        return None
    if newest in read_quarantine():
        return None  # already quarantined → idempotent, never re-alert
    fallback = older_runnable_version(cache_parent, newest)
    if fallback is None:
        return None  # no known-good older version → leave it to the stub's backstop
    return (newest, fallback)
