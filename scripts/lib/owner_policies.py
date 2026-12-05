"""Owner policy records: where a janitor kind the owner authorised IN PERSON is recorded.

WHY this file exists (TRDD-3Q2S97DT phase B): a PROJECT-domain kind normally needs an approving
`trdd` before `open_ticket` accepts it. `worktree-review` is the single exception the owner
authorised in person, and its authority is recorded HERE, once, with the sha256 of the owner's own
words, so the permission is auditable instead of living in a caller that could pass any card id.

PROVENANCE ONLY: the hash records which owner words the decision came from; it is not a credential
and changes no admission. No code consults POLICIES to grant anything, so `open_ticket` still
refuses `worktree-review` as an unknown kind.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    """One owner-authorised exception: kind -> the card that records the owner's decision."""

    kind: str
    card: str
    owner_quote_sha256: str
    scope: str


POLICIES: tuple[Policy, ...] = (
    Policy(
        kind="worktree-review",
        card="3Q2S97DT",
        owner_quote_sha256="c9dbff6fc0433898938e2ce8cb37feef513630df0d73126699ee5ca704a3ba6e",
        scope="project",
    ),
)


def policy_for(kind: str) -> Policy | None:
    """The policy recorded for `kind`, else None. Exact match only: no substring, no case folding."""
    for pol in POLICIES:
        if pol.kind == kind:
            return pol
    return None
