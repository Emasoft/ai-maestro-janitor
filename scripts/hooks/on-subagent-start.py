#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""SubagentStart hook — record a spawned background agent (TRDD-82OP4EN9 W1).

WHY: the pending-agents manifest is what lets a night-run session
deterministically resume its BACKGROUND agents after a session-limit /
rate-limit kill — dispatch's resume phases read it and list each entry as a
SendMessage-resume line. Without this record the main session can only *hope*
to remember its forks (2026-07-08: four forks died at the 5h cap and needed a
manual "resume").

Payload contract (hook reference, verified 2026-07-08): SubagentStart carries
``agent_id`` (plus session_id/transcript_path/cwd/permission_mode). There is
NO description field in the documented schema — we store the best label
present (``agent_type``/``description`` when a build supplies one, else "")
and key everything on the id.

A hook fault must NEVER break an agent spawn: everything is wrapped and the
hook ALWAYS exits 0 (matching every other janitor hook's discipline).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# The janitor's own agents work the memory corpus themselves; a recall nudge would only add noise there.
_JANITOR_AGENT_PREFIX = "ai-maestro-janitor:"


def _nudge_line(state, plugin_root: str, agent_type: str, project_dir: str) -> str | None:
    """The line naming the TRDD the branch names, for a new subagent (TRDD-UDQLNMWP), or None.

    WHY at SubagentStart: UserPromptSubmit fires for the main loop only, so a subagent never sees the recall
    invite; additionalContext of this hook reaches the subagent. Option memory_turn_nudge (default ON). The
    payload carries no prompt, so the card comes from the branch name only.
    """
    if agent_type.startswith(_JANITOR_AGENT_PREFIX) or not project_dir:
        return None
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_MEMORY_TURN_NUDGE", default=True):
        return None
    # memory_turn_nudge imports its siblings bare, which needs scripts/lib on sys.path as well.
    lib_dir = str(Path(plugin_root) / "scripts" / "lib")
    if lib_dir not in sys.path:
        sys.path.insert(0, lib_dir)
    import memory_turn_nudge  # noqa: E402 - local module, not PyPI

    ids, known, source = memory_turn_nudge.current_trdds("", project_dir)
    return memory_turn_nudge.nudge_line(ids, known, source)


def main() -> int:
    raw = ""
    try:
        if not sys.stdin.isatty():
            raw = sys.stdin.read()
    except (OSError, ValueError):
        raw = ""

    agent_id = ""
    desc = ""
    cwd_fallback = ""
    transcript = ""
    agent_dir = ""
    try:
        payload = json.loads(raw) if raw.strip() else {}
        if isinstance(payload, dict):
            agent_id = str(payload.get("agent_id", "") or "")
            # Not in the documented schema — tolerated best-effort extras only.
            desc = str(payload.get("agent_type", "") or payload.get("description", "") or "")
            cwd_fallback = str(payload.get("cwd", "") or "")
            # The RECOVERY handle. The payload carries no prompt, so if a resume of
            # this agent ever fails, its transcript is the only faithful source of the
            # job it was given (its first user message IS the spawn prompt).
            transcript = str(payload.get("transcript_path", "") or "")
            # ...but ONLY when it is the AGENT's own transcript. Workflow-spawned
            # subagents get the PARENT SESSION's transcript_path in this payload
            # (measured 2026-08-04: 12 workflow-subagents all recorded the parent's
            # file, while an Agent-tool spawn in the same manifest recorded its own).
            # Storing that turns the recovery handle into a trap — respawn_prompt
            # would read the SESSION's first user message and rebuild a completely
            # unrelated job, silently and plausibly. Transcripts are named
            # `<session-id>.jsonl`, so a stem equal to session_id PROVES the file is
            # the session's, not the agent's. Empty is honest: spawn_prompt("")
            # already yields "" and the caller reports the prompt as unrecoverable.
            # Having REJECTED the parent's path, derive the LAZY resolution root, so the
            # blanking leaves a way back instead of nothing. The agent's own transcript
            # does not exist yet at SubagentStart — it appears at
            # `<projects>/<slug>/<session_id>/subagents/[workflows/wf_<runid>/]agent-<id>.jsonl`
            # only once the agent produces its first turn — so a path cannot be resolved
            # now, only a directory to search later (`pending_agents.resolve_transcript`).
            #
            # This MUST stay INSIDE the guard, and the reason is the whole point of the
            # guard: `Path(transcript).parent` is the `<projects>/<slug>` dir ONLY when the
            # payload carried `<slug>/<session_id>.jsonl`, which is exactly what the stem
            # check just proved. In the ELSE case the payload already gave the AGENT's own
            # transcript, whose parent is `<slug>/<session_id>/subagents[/workflows/wf_…]`
            # — joining `session_id/subagents` onto THAT yields a path that can never
            # exist, and storing it would re-commit this card's original sin in mirror
            # image: a knowingly-unresolvable path recorded as if it were a fact. That
            # branch needs no root anyway — it has the real file.
            session_id = str(payload.get("session_id", "") or "").strip()
            if session_id and transcript and Path(transcript).stem == session_id:
                agent_dir = str(Path(transcript).parent / session_id / "subagents")
                transcript = ""
    except (ValueError, TypeError):
        return 0
    if not agent_id.strip():
        return 0

    plugin_root = os.environ.get("CLAUDE_PLUGIN_ROOT", "").strip()
    if not plugin_root:
        return 0
    # scripts/ (not scripts/lib/) on sys.path + package import — the idiom every
    # janitor hook uses so the CPV validator recognises the local-sibling import.
    sys.path.insert(0, str(Path(plugin_root) / "scripts"))
    try:
        from lib import pending_agents, state  # noqa: E402 - local package, not PyPI
    except Exception:  # noqa: BLE001 - a broken lib must not break the spawn
        return 0

    # Guarded cwd fallback (never clobber the reserved env var session-wide).
    if cwd_fallback and not os.environ.get("CLAUDE_PROJECT_DIR", "").strip():
        state.set_project_dir_override(cwd_fallback)

    try:
        state.init_state()
        pending_agents.add(agent_id, desc, transcript=transcript, agent_dir=agent_dir)
    except Exception as exc:  # noqa: BLE001 - fail-open, always exit 0
        try:
            state.log_line("subagent-start", f"manifest add failed: {exc}")
        except Exception:  # noqa: BLE001
            # why: the hook must exit 0 (module docstring), so the broad catch stays; log_line can fail in
            # any way, and the manifest failure above is then named on stderr.
            # why: with fd 2 closed sys.stderr is None, and print would write to stdout, the hook protocol
            # channel; so the write is skipped then. A broken stream raises OSError or ValueError below.
            try:
                if sys.stderr is not None:
                    print("[on-subagent-start] manifest add failed; log line not written", file=sys.stderr)
            except (OSError, ValueError):
                pass
    # A separate guard: the manifest record is the recovery handle and must not depend on the nudge.
    try:
        line = _nudge_line(state, plugin_root, desc, os.environ.get("CLAUDE_PROJECT_DIR", "").strip() or cwd_fallback)
        if line is not None:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": line}}))
    except Exception:  # noqa: BLE001 - fail-open, always exit 0; a lost nudge costs one line of context
        # why: the nudge is optional context, so its failure is named on stderr and the spawn goes on.
        try:
            if sys.stderr is not None:
                print("[on-subagent-start] current-TRDD nudge failed; no line added", file=sys.stderr)
        except (OSError, ValueError):
            pass
    return 0


if __name__ == "__main__":
    # Bare main() — side effects live inside it so the module is import-safe,
    # matching the other janitor hooks.
    main()
