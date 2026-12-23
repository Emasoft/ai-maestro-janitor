"""The machine upkeep that every session start used to do, as one daemon task (TRDD-HYHUEHDK, TRDD-B5EPNXD9).

Two parts, each beat:
  upkeep()               rules, rule references, orphaned rules, recommended settings, the USER memory mirror and the
                         lean-ctx allowlist. Rules of a project install go to each live project root.
  repair_rate_limited()  a rate-limited.flag without rate-limited-since.ts is a failed turn whose session ended before
                         it could write the rest: the missing file and the recovery request are written once.

CLAUDE_PLUGIN_OPTION_SESSION_UPKEEP_ENABLED=0 switches the task off. The test suite sets it, because a daemon that a
test starts finds the real projects of the machine and would write rules there.
Under the kill switch the beat does nothing: a deliberate stop also stops the memory mirror (accepted in the card).
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterable
from pathlib import Path

import fleet_scan
import global_state as gs
import harness_backend
import leanctx_allowlist
import memory_scopes
import rules_installer as ri
import settings_ensurer
import state
from commit_requests import plugin_tree

# The failure handler writes the flag first and the rest right after: a younger flag is still its work.
_FLAG_GRACE_S = 30
# Six beats and more, so a daemon that was away for a while still finds the sessions that ended meanwhile.
_RECENT_TRANSCRIPT_S = 6 * 3600


def _log(message: str) -> None:
    state.log_line("daemon", f"session-upkeep: {message}")


def run() -> None:
    """One beat. Raises when a step failed, so the daemon counts a failed run."""
    if gs.kill_switch_present() or not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_SESSION_UPKEEP_ENABLED", True):
        return
    now = int(time.time())
    live = live_project_roots(now)
    errors: list[str] = []
    try:
        repair_rate_limited(sorted({*live, *recent_project_roots(now)}), now)
    except OSError as exc:
        errors.append(f"repair_rate_limited: {type(exc).__name__}")
    tree = plugin_tree("rules", ".claude-plugin/plugin.json")
    if tree is None:
        errors.append("no plugin folder with rules was found")
    else:
        try:
            upkeep(tree, live)
        except RuntimeError as exc:
            errors.append(str(exc))
    if errors:
        raise RuntimeError("; ".join(errors))


def live_project_roots(now: int) -> list[str]:
    """Every project with a running session, without the agents a running ai-maestro server owns: the session hook
    leaves those alone too."""
    return sorted({
        inst.project_root
        for inst in fleet_scan.gather_fleet(now=now)
        if inst.project_root
        and inst.diagnosis != "server_owned"
        and not harness_backend.root_under_agents_home(inst.project_root)
    })


def recent_project_roots(now: int) -> list[str]:
    """Projects whose newest transcript is recent. A session that ended has no process left to scan."""
    roots: set[str] = set()
    for folder in (Path.home() / ".claude" / "projects").glob("*"):
        try:
            newest = max((entry.stat().st_mtime, entry.path) for entry in os.scandir(folder) if entry.name.endswith(".jsonl"))
        except (OSError, ValueError):  # ValueError: no transcript in it
            continue
        if now - newest[0] > _RECENT_TRANSCRIPT_S:
            continue
        for line in reversed(fleet_scan._tail_lines(newest[1])):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            cwd = row.get("cwd") if isinstance(row, dict) else None
            if isinstance(cwd, str) and cwd:
                root = fleet_scan.find_janitor_root(cwd)
                if root and not harness_backend.root_under_agents_home(root):
                    roots.add(root)
                break
    return sorted(roots)


def upkeep(plugin_root: Path, live_roots: Iterable[str]) -> None:
    """Every step of design point 7. One failing step does not stop the others; they are raised together at the end."""
    projects = ["", *live_roots]  # "": the user scope alone, also when no session runs
    # The daemon outlives an uninstall by days. Without this check it would put the rules and settings back.
    if not any(ri._detect_install_scopes(project) for project in projects):
        return
    errors: list[str] = []

    def step(name: str, action: Callable[..., object], *args: object) -> None:
        try:
            done = action(*args)
        except Exception as exc:  # noqa: BLE001 - collected, raised below
            errors.append(f"{name}: {type(exc).__name__}")
            return
        if isinstance(done, list) and done:
            _log(f"{name}: {', '.join(map(str, done))}")

    for project in projects:
        step("install_rules", ri.install_rules, plugin_root, project)
    step("install_references", ri.install_references, plugin_root)
    for project in projects:
        step("remove_orphaned_rules", ri.remove_orphaned_rules, project)
    step("ensure_recommended_settings", _settings)
    step("sync_user_memory_mirror", _mirror)
    # Not logged: it names every command on every beat, changed or not.
    step("ensure_janitor_allowed", lambda: bool(leanctx_allowlist.ensure_janitor_allowed()))
    if errors:
        raise RuntimeError("; ".join(errors))


def _settings() -> list[str]:
    changed = settings_ensurer.ensure_recommended_settings()
    return [*changed["env_added"], *changed["top_level_set"]]


def _mirror() -> list[str]:
    return ["restored from the mirror"] if memory_scopes.sync_user_memory_mirror() == "restored" else []


def repair_rate_limited(roots: Iterable[str], now: int) -> list[str]:
    """Design point 6. Returns the repaired roots. The failure starts at the time of the flag file."""
    repaired: list[str] = []
    rotator = gs.global_state_dir().parent / "oauth-rotator"
    request = rotator / "recovery-requested.ts"
    for root in roots:
        folder = Path(root) / ".janitor" / "state"
        flag, since = folder / state.RATE_LIMITED_FLAG, folder / state.RATE_LIMITED_SINCE_FILE
        try:
            started = int(flag.lstat().st_mtime)
            if now - started < _FLAG_GRACE_S or since.exists() or (folder / state.DISARMED_FLAG).exists():
                continue
        except OSError:  # no flag, or a root the OS refuses
            continue
        # Same gate as the failure handler: without the opt-in nothing may touch the accounts. The request goes first:
        # the since file ends the repair, so a request that failed after it would never be written.
        if (rotator / "opt-in.flag").exists() and not request.exists():
            state.atomic_write(request, str(started))
        try:
            state.atomic_write(since, str(started))
        except OSError:
            continue
        repaired.append(root)
        _log(f"{root}: failed turn without its start time, completed from the flag file")
    return repaired
