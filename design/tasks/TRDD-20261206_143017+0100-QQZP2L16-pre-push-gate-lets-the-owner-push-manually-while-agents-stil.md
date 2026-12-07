---
trdd-id: QQZP2L16
title: Pre-push gate lets the owner push manually while agents still go through publish.py
column: todo
status: tasked
created: 2026-12-06T14:30:17+0100
updated: 2026-12-07T02:56:30+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-06T14:30:17+0100
parent-trdd: I0GZS7XT
relevant-rules: [39.1, 40.1]
derived: true
implementation-commits: [b6e0d4c2a, 056c9cdc4]
---

# Pre-push gate lets the owner push manually while agents still go through publish.py

Derived from TRDD-I0GZS7XT (PRRD G39.1: owner must be able to push at any time and rewrite history). git-hooks/pre-push routes default-branch, tag and ref-deletion pushes to publish.py --gate G0 (publish.py:1290-1310), which refuses any push not started by publish.py, owner included. Design an owner exemption that agents cannot trigger (agents share the owner identity), keeping secret scans. Conflicts with the project CLAUDE.md working rule that pushes go through publish.py only: that rule binds agents; confirm with the owner how the hook tells them apart.

## Approval log

- 2026-12-06T14:30:17+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Description

2026-12-06: an environment variable (CLAUDECODE) cannot separate owner from agent; an agent can unset it. Candidate signal: an interactive TTY confirmation an agent cannot supply. Owner decision pending.

## Owner decision

Owner, 2026-12-06, verbatim, answering how the pre-push hook should let the owner through: "what are you talking about??? this is a mod! mods can directly intervene even on non-interactive terminals! just consult the mods-expert-development agent! About the rest, my agents are using my account so they must be allowed to push. it is intended to, since they act on my behalf. just let them push. but they still have to respect the publish.py --gate, because no plugin can be published without being validated and checked to be 100% secure. no plugin must ever reach github without the publish.py --gate getting the cpv plugin validation (only warnings are allowed)! this is why the publish.py is enforced by the push hook!"

## Plan 2026-12-06

Outcome: owner and agents may push from this checkout; every content push must pass publish.py --gate with CPV (warnings allowed). The mods expert found no mod is needed: a mod sees only commands Claude runs, so the git hook stays the enforcing layer.
1. Gate blocks every non-zero CPV exit. It passes codes 5 and above today, including 124 (CPV aborted unfinished). In the pinned CPV v5.23.1, warnings alone exit 0.
2. Gate checks the commit being pushed, not the working tree. Preferred: a temporary worktree of that commit, because a clean-tree rule would refuse the owner whenever an agent has edits open. Prove the gate passes there first.
3. Remove the check that only publish.py may start a push, and let an unchanged version through so history can be rewritten. First check what relies on a version bump (marketplace notify, auto-update, integrity pin).
4. Feature branches run the full gate. Branch deletion skips it. Deleting a release tag or the default branch keeps today's refusal until the owner says otherwise.
5. The Bash guard refuses git push --no-verify and core.hooksPath changes run by Claude.
6. Update CLAUDE.md, the publish-pipeline memory page and this card's title.
Known gaps: clones without the hook, edits on the GitHub website or API, the owner's own --no-verify. CPV's publish.py template carries the same refusal for other plugins and needs its own issue.
Open for the owner: G39.1 says pull requests are mandatory for everybody but the owner, while the decision above lets agents push directly on the owner's behalf. Rewriting the 434 existing tags would gate each commit.
Progress: step 1 landed in b6e0d4c2a. NEXT, before step 3: the hook itself must refuse deleting a release tag or the default branch, also when sent together with a feature branch. Today a mixed push skips the gate (git-hooks/pre-push skips deletions without setting release_push), and a deletion sent alone is refused only by the orchestrator check that step 3 removes. Check first whether publish.py ever deletes a remote tag.
Step 2 method is undecided: the advisor preferred refusing unless the pushed commit is checked out and clean; a temporary worktree does not block the owner on an agent's open edits but may rebuild the compiled parts each time. Measure the worktree gate's time and disk use first (45 GB free on 2026-12-06), at normal machine load.
2026-12-07: step (a), refusing deletion of a tag or the default branch, landed in 056c9cdc4; publish.py was checked and only pushes refs. NEXT is gating the pushed commit (step 2); on hold while the project disk is nearly full (12 GB free), behind TRDD-JM1U649N.
