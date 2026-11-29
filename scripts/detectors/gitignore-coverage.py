#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""gitignore-coverage detector — does the ignore file cover every private class? TRDD-6WM4BFKF.

PREVENTIVE, not remedial. The three adjacent detectors (`tracked-ignored`, `memory-scope-leak`,
`project-memory-tracked`) all start from the assumption that `.gitignore` is already correct.
This one asks the prior question, because on Claude Code TRACKED == SHIPPED == PUBLIC: a plugin
ships its whole tracked repo, so a missing pattern publishes private data to every installer.

Coverage is decided by `git check-ignore`, never by parsing `.gitignore` here — see
`lib/gitignore_coverage`. Fails OPEN: no repo, no git, or an unreadable index means silence, not
a false alarm. The credential classes are the janitor's own duty (TRDD-V4DQJ1NV): a missing rule or a
tracked credential file is reported HIGH on every fire, and `scripts/gitignore_guard.py` fixes the rule.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import findings_ledger  # noqa: E402
import gitignore_coverage as gc  # noqa: E402
import state  # noqa: E402


def _git_verdicts(root: Path, paths: list[str]) -> dict[str, str]:
    """Git's own answer for every path, in ONE call: {path: "ignored" | "negated" | "unmatched"}.

    `git check-ignore -v -n -z --stdin` over all paths replaces one `-q` call per tracked file
    (~1,800 on this repo, hourly). `-v -n` is also what makes a NEGATION visible: `-q` answers
    "not ignored" both for a path no rule mentions and for one a `!` line deliberately
    re-includes, and those must diverge — the re-included path is tracked ON PURPOSE (this
    repo's `.trashcan/` markers, the `.claude/project/memory/**` block) and must never be an
    offender even when it sits inside a private class by name. `-z` output is NUL groups of
    four: source, line, pattern, path; an empty pattern means no rule at all. Exit 1 only says
    "nothing ignored" and is a valid answer. A missing verdict reads as "unmatched" — the LOUD
    direction for coverage (the class is reported uncovered), so a failed call is never a
    silent pass.
    """
    if not paths:
        return {}
    res = state.run_subprocess(
        ["git", "-C", str(root), "check-ignore", "-v", "-n", "-z", "--no-index", "--stdin"],
        timeout=30, detector_name="gitignore-coverage", input="\0".join(paths) + "\0",
    )
    if res is None or res.returncode not in (0, 1):
        return {}
    fields = res.stdout.split("\0")
    verdicts: dict[str, str] = {}
    for i in range(0, len(fields) - 3, 4):
        pattern, path = fields[i + 2], fields[i + 3]
        verdicts[path] = (
            "negated" if pattern.startswith("!") else "ignored" if pattern else "unmatched"
        )
    return verdicts


def _report_high(root: Path, code: str, msg: str) -> None:
    """Print one HIGH line and record it in the findings ledger.

    WHY HIGH and not an advisory (TRDD-V4DQJ1NV): the dispatcher keeps a line with the word HIGH on
    stdout even from an advisory detector (`_URGENT_LINE_RE`), so this reaches the agent on every fire
    until the cause is fixed; the ledger row survives a session that never reads the heartbeat.
    """
    print(f"⟦gitignore-coverage⟧ HIGH: {msg}")
    try:
        findings_ledger.record(sev="HIGH", code=code, src="gitignore-coverage", msg=msg, project_dir=root)
    except Exception:  # noqa: BLE001 - the mailbox must never break the alarm, which was printed above
        state.log_line("gitignore-coverage", "ledger write failed; HIGH line printed, not recorded")


def main() -> int:
    root = state.project_root()
    if not (root / ".git").exists():
        # TRDD-IEBZ4JC5 (a): a non-repo root with a registered track-repo probes THAT
        # repo's coverage; nothing registered → say so, never a silent skip.
        repo = state.tracked_repo(str(root))
        if repo is None:
            state.log_line(
                "gitignore-coverage",
                "project root is not a git repo and no .janitor/track-repo is registered — skipping",
            )
            return 0
        root = repo

    tracked_res = state.run_subprocess(
        ["git", "-C", str(root), "ls-files", "-z"], timeout=30, detector_name="gitignore-coverage",
    )
    tracked: list[str] = []
    if tracked_res is not None and tracked_res.returncode == 0:
        tracked = [p for p in tracked_res.stdout.split("\0") if p]

    verdicts = _git_verdicts(root, [c.probe for c in gc.PRIVATE_CLASSES] + tracked)

    def ignored(rel: str) -> bool:
        return verdicts.get(rel) == "ignored"

    def negated(rel: str) -> bool:
        return verdicts.get(rel) == "negated"

    uncovered = gc.uncovered_classes(ignored)
    offenders = gc.tracked_offenders(tracked, negated)

    # Credential classes are the janitor's own duty (TRDD-V4DQJ1NV): HIGH, with the fix named; every
    # other class keeps the advisory line below. WHY the `verdicts` guard: `_git_verdicts` returns {}
    # when git failed, which reads as "every class uncovered"; that is not a measurement, so it must
    # never become a HIGH finding. The credential classes then fall back to the advisory line.
    git_answered = bool(verdicts)
    cred_uncovered = [c for c in uncovered if c.credential and git_answered]
    uncovered = [c for c in uncovered if c not in cred_uncovered]
    cred_tracked = gc.credential_offenders(tracked, negated)
    offenders = [p for p in offenders if p not in cred_tracked]

    if cred_uncovered:
        guard = Path(__file__).resolve().parent.parent / "gitignore_guard.py"
        names = ", ".join(f"{c.name} (`{c.pattern}`)" for c in cred_uncovered)
        _report_high(
            root, "GITIGNORE-CRED",
            f"{len(cred_uncovered)} credential class(es) NOT covered by .gitignore: {names} — the next such file is "
            f"published to every installer. The janitor fixes it itself: `python3 {guard} ensure --repo {root}`, "
            f"then commit .gitignore by name; this line repeats on every fire until the rule is in.",
        )
    if cred_tracked:
        shown = ", ".join(cred_tracked[:5])
        more = f" +{len(cred_tracked) - 5} more" if len(cred_tracked) > 5 else ""
        _report_high(
            root, "GITIGNORE-CRED-TRK",
            f"{len(cred_tracked)} credential file(s) are TRACKED, so they are published with the repo: {shown}{more} — "
            f"a rule does not untrack them and the janitor never does: a human decides `git rm --cached <path>` "
            f"(never a working-tree delete) and rotates the credential if it was real; a deliberate public fixture "
            f"is kept with a `!<path>` line in .gitignore.",
        )

    if uncovered:
        names = ", ".join(f"{c.name} (add `{c.pattern}`)" for c in uncovered[:6])
        more = f" +{len(uncovered) - 6} more" if len(uncovered) > 6 else ""
        print(
            f"⟦gitignore-coverage⟧ {len(uncovered)} private class(es) NOT covered by .gitignore: "
            f"{names}{more} — on Claude Code a plugin ships its whole TRACKED tree, so the next "
            f"such file is published to every installer."
        )
    if offenders:
        # Deliberately separate: a rule does not untrack anything, so this needs `git rm --cached`
        # and NOT a working-tree delete. Saying so at the point of the finding is the whole value.
        # "present or not": an offender may be tracked with NO rule for it (matched by the class
        # table) — the case the coverage line's "next such file" wording would otherwise hide.
        shown = ", ".join(offenders[:5])
        more = f" +{len(offenders) - 5} more" if len(offenders) > 5 else ""
        print(
            f"⟦gitignore-coverage⟧ {len(offenders)} file(s) in a private class are still "
            f"TRACKED: {shown}{more} — a rule, present or not, does not untrack them; remedy "
            f"is `git rm --cached <path>` (never a working-tree delete)."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
