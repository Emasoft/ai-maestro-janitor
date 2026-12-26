#!/bin/sh
# Run a janitor hook script, failing OPEN when the plugin tree is not there.
#
# WHY THIS EXISTS (measured 2026-08-20, janitor#281 / janitor#271 / TRDD-4OFMHOZ7):
# `uv run --script --quiet <MISSING FILE>` exits **2**. For a PreToolUse hook, exit 2 is
# not "the command failed" — it is the BLOCKING code, the one that DENIES the tool call.
# Any other non-zero exit is merely logged and execution continues.
#
# A plugin update / `/reload-plugins --force` empties the ACTIVE version directory in
# place while it refetches. During that window every hook command in hooks.json points at
# a path that no longer exists, so all six PreToolUse hooks exit 2 at once and EVERY Bash
# and Edit call in EVERY live session is denied until the refetch lands — reported as
# ~15 minutes of a session that cannot use a tool. The non-atomic refetch is upstream's;
# turning a transient file-absence into a session-wide lockout was ours, and this is our
# half of the fix.
#
# The distinction that makes it safe: "the script is not there" and "the script decided to
# deny" must not collapse into the same exit code. So this wrapper answers 0 (no opinion)
# for the absent case and passes the script's own exit code through otherwise (the one other 0
# is the janitor#449 case below, never for PreToolUse) — a hook that is present keeps its full
# ability to exit 2 and block, which is exactly what pre-bash-safety and the publish lock
# depend on. A blanket `|| exit 0` would have masked real denials; that is the trap here.
#
# If THIS wrapper is itself missing (same emptied-directory window), the shell cannot open
# it and exits 127 — non-zero but NOT 2, so it is non-blocking by the same rule. The
# failure mode is fail-open at every layer, by construction.
set -u
# `--only-if TEXT` before the script: start it only when the payload holds TEXT, else answer 0. For a hook that can only
# matter then (gh_register_hook.py needs a github.com URL in the output), so an ordinary call costs one grep and not a
# uv and a Python start (janitor#419). Never for a guard: a guard judges every call itself.
need=""
if [ "${1:-}" = "--only-if" ]; then
  need="${2:-}"
  if [ "$#" -ge 2 ]; then shift 2; else shift; fi
fi
script="${1:-}"
[ -n "$script" ] || exit 0
[ -f "$script" ] || exit 0
shift
# janitor#449: uv's OWN launch error `Interrupted system call (os error 4)` (EINTR from
# getcwd) also exits **2**, the blocking code, so a transient failure of uv before our script
# ran DROPPED the user's UserPromptSubmit prompt. It is not the script's verdict, so it is
# retried (max 3 launches). The match is exit 2 AND the anchored text "Interrupted system call
# (os error 4)" on stderr; any other exit-2 message passes through untouched. A real deny that
# quotes that exact text is also retried. The retries start from / when CLAUDE_PROJECT_DIR is
# set and the script and temp paths are absolute: getcwd of the project folder is what fails,
# so a retry from the same folder fails too. JANITOR_HOOK_FROM_ROOT tells pre-tool-dispatch.py
# that part of its hook timeout is already spent. When the retries are used up, the exit 2 stays
# for a payload that names PreToolUse, or no event at all, with a message saying that nothing was
# checked: a safety guard is never skipped. Every other event answers 0 (no opinion, like the
# missing-file case above), because exit 2 there drops a prompt, forces a Stop to continue, or
# blocks a config change over a fault that lasts minutes.
# stdin, stdout and stderr go through temp files so the retry can replay the payload and a
# failed attempt's output is never emitted. If the temp dir cannot be made, behave as before.
tmp=$(mktemp -d 2>/dev/null) || exec uv run --script --quiet "$script" "$@"
trap 'rm -rf "$tmp"' EXIT
cat >"$tmp/in" 2>/dev/null || :
if [ -n "$need" ] && ! grep -qF -- "$need" "$tmp/in" 2>/dev/null; then
  exit 0
fi
attempt=0
while :; do
  attempt=$((attempt + 1))
  uv run --script --quiet "$script" "$@" <"$tmp/in" >"$tmp/out" 2>"$tmp/err"
  rc=$?
  if [ "$rc" -eq 2 ] && grep -q 'Interrupted system call (os error 4)' "$tmp/err" 2>/dev/null; then
    if [ "$attempt" -lt 3 ]; then
      # WHY the two conditions: without CLAUDE_PROJECT_DIR the hooks fall back to the process
      # folder, which must then stay the project; a relative path would not resolve from /.
      if [ -n "${CLAUDE_PROJECT_DIR:-}" ]; then
        case "$script:$tmp" in
          /*:/*) cd / 2>/dev/null && export JANITOR_HOOK_FROM_ROOT=1 ;;
        esac
      fi
      continue
    fi
    # WHY PreToolUse is tested first: it must block even if the payload also holds another event name.
    if ! grep -q '"hook_event_name"[[:space:]]*:[[:space:]]*"PreToolUse"' "$tmp/in" 2>/dev/null &&
      grep -q '"hook_event_name"[[:space:]]*:[[:space:]]*"' "$tmp/in" 2>/dev/null; then
      echo "janitor hook-run.sh: uv failed with EINTR (os error 4) on 3 attempts; failing open: $script" >&2
      exit 0
    fi
    # WHY: the bare uv error reads like a denial, so an agent stops instead of retrying the call.
    # The dialog is named because one was open during a lockout of over an hour reported on janitor#449; not reproduced.
    hint=""
    [ "$(uname -s 2>/dev/null)" != Darwin ] || hint=" One possible cause: macOS shows an open dialog that asks to allow access to a disk or folder; report it, so that the user can look for one."
    echo "janitor: the hook could not start (uv: interrupted system call, 3 attempts). Nothing was checked; this is not a decision about your call. The disk of the working folder may not be answering.$hint Wait a few minutes and retry the same call, do not work around it." >>"$tmp/err"
  fi
  break
done
cat "$tmp/out"
cat "$tmp/err" >&2
exit "$rc"
