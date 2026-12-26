#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""memory-librarian — SURFACE (never mutate) memory aggregation/conflict candidates.

The librarian half of the memory system (TRDD-c77dae09). The user's directive:
the memory corpus is "like a wiki — each page contains everything about one
topic"; scattered same-topic notes should be consolidated into one canonical
page, and tangential mentions should LINK the canonical page rather than
duplicate its facts. That re-organization is the JANITOR's job ("memory is the
job of the janitor, that as a librarian classifies and organizes the library").

THIS DETECTOR IS THE FIRST, SAFE SLICE — it SURFACES, it does NOT mutate.
Per the spec's separation of powers (the ADDENDUM): the janitor *detects and
surfaces* aggregation candidates and conflicting-memory candidates; an AGENT
(not this detector) makes the actual conscious merge/correction decisions. So:

  * ZERO mutation of the memory corpus. This detector NEVER moves, merges,
    edits, or deletes a single memory note (RULE 0 — the load-bearing safety
    invariant). It only READS the corpus (via `memgrep`) and WRITES a proposal
    file (`memory-reorg-proposed.md`, which is NOT a note) + emits one heartbeat
    line.
  * The agent-reasoned auto-merge (LLM-on-cadence) is explicitly OUT OF SCOPE.

Detection (cheap, no-LLM — driven off `memgrep index`/`links`):
  * AGGREGATION candidates — clusters of ≥2 notes sharing a topic (≥1 frontmatter
    tag) that a librarian could consolidate into one canonical wiki page.
  * CONFLICT candidates — same-topic note PAIRS that are NOT already cross-linked
    and therefore MIGHT duplicate/contradict. We surface the CANDIDATE; we do not
    decide a real conflict exists (that needs agent reasoning).

Graceful no-op (never crashes the heartbeat):
  * absent memory dir, empty corpus, or absent/unresolvable memgrep binary → exit
    silently with no output and no proposal file.
  * unchanged candidate set → silent (content-fingerprint dedupe, like the other
    detectors).

Project-scoped; the memory dir is the per-project agent corpus
(`~/.claude/projects/<slug>/memory/`). The private `user-mem/` sibling store is
EXCLUDED (privacy contract — the librarian never walks into user-mem). Never
touches user/global scope and never the project's own source tree.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import dedupe  # noqa: E402
import issue_catalog  # noqa: E402
import memory_scopes  # noqa: E402
import memory_split_lineage  # noqa: E402
import state  # noqa: E402
import tickets  # noqa: E402

# The librarian's own output file — written into the memory dir but it is NOT a
# memory note. Never scanned, never clustered, never mutated-as-a-note. (The
# non-note exclusion itself — this name, the index files, the whole `-proposed.md`
# detector-output family, and the PRIVATE user-mem store — lives in the shared
# SSOT `memory_scopes.is_note_file`, which every scan/parse site calls directly.)
PROPOSAL_NAME = "memory-reorg-proposed.md"

# The record-only ticket of the link and page-shape findings (janitor#424). Its row is generated from the design
# specs, so it is filed only once the catalog holds the code.
CORPUS_TICKET_CODE = "MEMCORP-003"
# The memgrep calls of the current pass that failed. WHY: a failed `links` call reads as "no findings", and a
# ticket must not be closed on that.
_memgrep_failures: list[str] = []

# Bounds so a huge corpus can never blow up the heartbeat. We cap the number of
# notes parsed, the clusters reported, and the conflict pairs reported.
_MAX_NOTES = 2000
_MAX_CLUSTERS_LISTED = 40
_MAX_PAIRS_LISTED = 40
# A degenerate topic shared by nearly every note (e.g. a project-wide label)
# would cluster the whole corpus into one useless blob. Skip any topic carried
# by more than this many notes — it is not a useful consolidation topic.
_MAX_CLUSTER_SIZE = 12

# Token-overlap clustering threshold: two notes are "same topic" via their
# name+description when they share at least this many SIGNIFICANT tokens. Tags
# are the primary signal, but real harness-authored notes (`# Memory` directive)
# carry name+description and often NO `tags:` — so a token-overlap path is what
# makes the detector actually fire on the real corpus. Requiring ≥2 shared
# significant tokens (not 1) avoids clustering on a single common word.
_MIN_SHARED_TOKENS = 2

# Document-frequency gating (issue #35). A token shared across MANY notes of a
# scope is a generic THEME word, not a distinctive subject — and on a small,
# domain-clustered corpus it (plus one other common word) transitively collapses
# distinct subtopics into one FALSE cluster, eroding trust in the proposals. So a
# token is excluded from edge-formation when its document-frequency (notes
# containing it) exceeds `_GENERIC_DF = max(_GENERIC_DF_FLOOR, ceil(n*RATIO))`.
# A token shared across a would-be cluster of K notes has df ≥ K, so any cluster
# bigger than `_GENERIC_DF` loses its common tokens and breaks apart, while a
# genuine 2-4 note duplicate (distinctive tokens, df ≤ the floor) still forms. The
# FLOOR is load-bearing for the small-corpus FP; the RATIO governs large corpora.
_GENERIC_DF_FLOOR = 4
_GENERIC_DF_RATIO = 0.34

# CONFLICT-only overall-similarity gate (issue #35, second half). The df filter above
# bounds how generic a single token may be, but on a small corpus it still admits a lot:
# with n=38 the cutoff is 13, so a token present in a THIRD of the notes counts as
# "distinctive", and one such token alone spans C(13,2)=78 pairs. Two of them co-occurring
# is routine, so `_MIN_SHARED_TOKENS` is met by notes that merely share a domain.
#
# A conflict is a STRONG claim, so it additionally requires the two notes to be broadly
# similar, not just to intersect twice. Measured on a 38-note corpus that surfaced 40
# candidates (saturating `_MAX_PAIRS_LISTED`, all later judged false): Jaccard over the
# full token sets ran min 0.026 / median 0.050 / max 0.286, and the single 0.286 pair was
# the one genuinely same-subject pair in the set. At 0.15 the 39 noise pairs drop and that
# pair survives — a 3x margin over the median, not a hairline fit.
_MIN_TOKEN_JACCARD = 0.15

# `memgrep index --markdown` block header: `## <path> — <name>` (em-dash spaced).
_BLOCK_RE = re.compile(r"^##\s+(?P<path>\S.*?)\s+—\s+(?P<name>.+?)\s*$")
_TAGS_RE = re.compile(r"^tags:\s*(?P<tags>.+?)\s*$")
_SUMMARY_RE = re.compile(r'^summary:\s*"?(?P<summary>.+?)"?\s*$')
# `memgrep links` line: `<from>:LINE -> <slug>  [<to-path>]`
_LINK_RE = re.compile(r"^(?P<from>\S+):\d+\s+->\s+\S+\s+\[(?P<to>[^\]]+)\]\s*$")
# `memgrep links --broken` line: same shape but the target token is the literal
# `[BROKEN]` marker (verified live: `./a.md:7 -> nonexistent  [BROKEN]`). We only
# need the SOURCE note (which page carries the dangling `[[link]]`).
_BROKEN_LINK_RE = re.compile(r"^(?P<from>\S+):\d+\s+->\s+(?P<slug>\S+)\s+\[BROKEN\]\s*$")
# `memgrep links --orphans` line: a bare path, one per line (`./nodesc.md`).
_ORPHAN_RE = re.compile(r"^(?P<path>\S+\.md)\s*$")
# The two shapes that DEFINE an addressable atom id on a page, so a `[[ATOM-…]]`
# link can resolve to the page carrying it (TRDD-JKJHV19B). A body atom leads its
# line with `^<id> [props…]` (the id half of the shared `_ATOM_MARKER_CORE` in
# memory_edit_verify); a lesson declares its id inside the footnote's address
# bracket, whose spelling varies (`id: X` and `id:X` both ship in the corpus).
_ATOM_ANCHOR_RE = re.compile(r"^\^(?P<id>[A-Za-z0-9_-]+)\s*\[")
_LESSON_ID_RE = re.compile(r"^\[\^[^\]]+\]:\s*\[[^\]]*?\bid:\s*(?P<id>[A-Za-z0-9_-]+)")

# Page-shape regexes — applied to a note's RAW text (not memgrep's index output,
# which is unreliable for frontmatter presence: a note with NO `description:`
# still emits a `summary:` line built from the body, verified live). So the shape
# pass reads each note file directly and is a cheap per-line regex scan.
#
# The canonical lessons section header (TRDD-c77dae09:188-189) — case-insensitive
# on READ (older notes may vary case), `&` accepted as a historical spelling of
# `and` so a pre-canonicalization note is not falsely flagged as missing it.
_LESSONS_SECTION_RE = re.compile(
    r"^\s*#{2,}\s+notes\s+(?:and|&)\s+lessons\s+learned\s*$",
    re.IGNORECASE,
)
# Footnote REFERENCE in the body: `[^N]` (N = one or more digits). The leading
# char-class excludes a `\[` escape so an escaped `\[^1]` is not counted.
_FOOTNOTE_REF_RE = re.compile(r"(?<!\\)\[\^(?P<n>\d+)\]")
# Footnote DEFINITION at line start: `[^N]:` — the only shape memgrep resolves.
_FOOTNOTE_DEF_RE = re.compile(r"^\s*\[\^(?P<n>\d+)\]:")
# Frontmatter key presence (within the leading `---`…`---` block). `name:` and
# `description:` are the two recall-load-bearing keys; `ocd:`/`lmd:` (aliases
# `created:`/`updated:`) are the per-element dates (advisory — older notes
# predate the convention).
_FM_KEY_RE = re.compile(r"^(?P<key>[A-Za-z_][\w-]*)\s*:")
# Same key shape but at ANY indentation — used only for the ocd/lmd date-presence
# advisory, which must accept a date nested under `metadata:` (`metadata.ocd`),
# not just a top-level `ocd:` (#33). `name`/`description` still use the
# top-level-anchored _FM_KEY_RE.
_FM_KEY_ANY_DEPTH_RE = re.compile(r"^\s*(?P<key>[A-Za-z_][\w-]*)\s*:")
# Wikimem tier keys (TRDD-bc16d602). `tier:`/`globs:` live NESTED under
# `metadata:` — in BLOCK style (`  tier: hub`) or FLOW style
# (`metadata: {tier: hub, globs: [...]}`), both of which memgrep's any-depth
# `fm.KEY` matches. These are SEARCH patterns (used with `.search`, not
# `.match`) anchored on start-of-line OR a `{`/`,` so the flow spelling is not
# silently invisible to the tier checks (found by simulation S10a: a flow-style
# `tier: component` skipped both checks entirely).
_FM_TIER_RE = re.compile(r"(?:^|[{,])\s*['\"]?tier['\"]?\s*:\s*['\"]?(?P<tier>[\w-]+)")
# NO trailing `\S` (issue #252). Requiring a non-space AFTER the colon makes this a
# SAME-LINE value scan, so a YAML BLOCK sequence — whose items live on the FOLLOWING
# lines — reads as "no globs at all". The check then inverted: `globs: []` (empty,
# inline) passed while five real entries in block form were flagged, teaching an agent
# that the correct spelling is unsupported and that emptying the field silences it.
# The reported fix — reuse `fm_keys_any_depth` — would REGRESS the other axis: that set
# is built with a `^`-anchored `.match`, so a FLOW-style `metadata: {…, globs: [...]}`
# registers only `metadata`. The `(?:^|[{,])` alternation below is exactly what
# simulation S10a added to see the flow spelling, so it must stay. Presence of the KEY
# is the whole test; an empty value already passed before this change and still does.
_FM_GLOBS_RE = re.compile(r"(?:^|[{,])\s*['\"]?globs['\"]?\s*:")
# `type:` (nested under `metadata:`, same block/flow duality as tier/globs above) —
# needed to exempt a `type: overview` scope-entry page from the hub globs check
# (janitor#243): an overview indexes a memory SCOPE, not a functionality, so it owns
# no file set and inventing a `globs:` value to satisfy the check would be a false
# ownership claim, strictly worse than the missing field it silences.
_FM_TYPE_RE = re.compile(r"(?:^|[{,])\s*['\"]?type['\"]?\s*:\s*['\"]?(?P<type>[\w-]+)")
# The radiating ray-list heading — legal on hub/aspect pages ONLY.
_APPLIES_TO_RE = re.compile(r"^\s*#{2,}\s+applies\s+to\s*$", re.IGNORECASE)
# Code-fence delimiters — the body shape scans MUST ignore fenced content (a
# component whose body shows a doc EXAMPLE containing `## Applies to` must not
# be flagged as radiating; found by simulation S10b). memgrep's own link parser
# is already fence-aware; this brings the line-wise shape scan to parity.
# A fence DELIMITER line only — the opener/closer of a fenced block. The negative
# lookaheads are load-bearing (issue #178): a PROSE line that merely BEGINS with an
# inline code span ('```fence``` or `inline code` is inert…') used to match, flip the
# strip-toggle IN with its closer on the SAME line, and silently swallow the rest of
# the body — including the `## Notes and lessons learned` heading, reported "missing"
# forever on a page that has it. A real delimiter (``` or ```lang / ~~~) never carries
# a second marker later on its own line, so requiring that distinguishes the two.
_FENCE_RE = re.compile(r"^\s*(?:```(?!.*```)|~~~(?!.*~~~))")
# Any ATX heading, with its level — used to find where the lessons section ENDS
# so a `[^N]:` definition can be located relative to it (issue #115 FP 1).
_HEADING_RE = re.compile(r"^\s*(?P<hashes>#{1,6})\s+\S")
# A `[[wikilink]]` target slug, up to an `|alias` or `#anchor`. Used for the
# corpus-wide reference index (issue #115) — NOT for link resolution, which
# stays memgrep's job.
_WIKILINK_RE = re.compile(r"\[\[(?P<slug>[^\[\]|#]+?)\s*(?:\|[^\[\]]*)?\]\]")
# The frontmatter `name:` key — a note's second resolvable slug (memgrep resolves
# a `[[link]]` by filename stem OR by this, per its issue #49).
_FM_NAME_VALUE_RE = re.compile(r"^name\s*:\s*[\"']?(?P<name>[^\"'\s]+)")

# Scope ranks, mirroring memgrep's `ScopeLayer` (memory.rs): references run
# strictly UPWARD (LOCAL → PROJECT → USER) and a DOWNWARD link is forbidden.
# Kept in sync deliberately — the two must not disagree about which direction is
# the violation, or the corpus gets contradictory repair advice.
_SCOPE_RANK = {"LOCAL": 0, "PROJECT": 1, "USER": 2}

# Bound the per-note shape read so a pathological note can't blow up the
# heartbeat. Notes are small; 4000 lines is already absurd for a memory page.
_MAX_NOTE_LINES = 4000
# Cap the page-shape findings listed in the proposal (one line per issue).
_MAX_SHAPE_FINDINGS = 60

# MEMORY.md index line: `- [Title](target.md) — hook.` (the write skill's shape).
# We only need the link TARGET (the `.md` file the line points at) to diff the
# index against the notes on disk. The target may be a bare basename or a
# Cap the rank-4 link/orphan/sync findings listed per scope.
_MAX_LINK_FINDINGS = 60

# A word-ish token: 3+ alphanumerics (drops 1-2 char noise like `a`, `to`, `of`).
_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")

# Common English / memory-jargon stopwords that carry no topic signal — excluded
# from token-overlap so notes don't cluster on filler. Kept small and obvious;
# domain words (oauth, rotator, memgrep, keychain, …) are intentionally NOT here.
_STOPWORDS = frozenset({
    "the", "and", "for", "with", "this", "that", "are", "was", "were", "from",
    "not", "but", "you", "your", "via", "use", "used", "uses", "using", "how",
    "why", "what", "when", "where", "which", "who", "into", "onto", "off", "out",
    "its", "has", "had", "have", "can", "could", "should", "would", "must",
    "memory", "memories", "note", "notes", "feedback", "reference", "lesson",
    "lessons", "fact", "facts", "page", "before", "after", "than", "then",
    "they", "them", "their", "there", "here", "about", "over", "under", "two",
    "one", "three", "read", "run", "set", "get", "see", "all", "any", "new",
    "never", "only", "back", "now", "way", "ways", "like", "just", "also",
    "more", "most", "some", "such", "each", "every", "per", "via", "vs",
    "first", "last", "next", "old", "good", "bad", "still", "even", "both",
    # DO-support and possession auxiliaries (TRDD-KNTZ79HE). The list already carried the
    # interrogatives (how/why/what/when) and `has`/`had`/`have`, but not `do`/`did`/`does` —
    # and `did` is the one that bites, because this corpus writes `description:` fields as
    # SYMPTOM QUESTIONS by convention ("did we decide…", "why did … disappear"). So the recall
    # style the memory system deliberately adopted was seeding the topic keys with a token that
    # carries no subject at all: `did` appeared in TWO of the three conflict-candidate keys
    # measured 2026-08-21, and `own` in the third. All three pairs were verified false.
    "did", "does", "own", "owns", "owned",
})

# ── Contradiction detection (issues #35/#38/#43) ──────────────────────────────
# A CONFLICT candidate is NOT mere topic co-membership — it needs an actual
# OPPOSING-CLAIM signal. Two notes that merely share a tag or a domain keyword
# (both filed under `user-preferences`, or both mentioning "cpv") are at most an
# AGGREGATION candidate, never a conflict. We surface a conflict only when two
# SAME-SUBJECT notes (sharing distinctive tokens) ALSO show a real contradiction:
# an antonym split across them, or a different NUMBER stated about the same
# subject (the canonical "retries 3×" vs "retries 5×" clash). This keeps conflict
# PRECISE (the issues' explicit ask) — complementary same-subject notes stay on
# the wider aggregation net, not mislabelled "conflicting".
_CONTRA_WINDOW = 4  # token proximity window around a shared subject

# Opposing term pairs — one side in note A, the other in note B ⇒ contradiction.
_ANTONYM_PAIRS: tuple[tuple[str, str], ...] = (
    ("always", "never"), ("enable", "disable"), ("enabled", "disabled"),
    ("allow", "forbid"), ("allow", "block"), ("allowed", "blocked"),
    ("true", "false"), ("keep", "delete"), ("add", "remove"),
    ("include", "exclude"), ("valid", "invalid"), ("correct", "incorrect"),
    ("required", "optional"),
)

# Word sequence INCLUDING bare numbers (which `_TOKEN_RE`, min 3 chars, drops) —
# the proximity-scoped contradiction scan needs ORDER and the digits `3`/`5`.
_WORD_SEQ_RE = re.compile(r"[a-z0-9]+")

# Coarse CATEGORY tags that file many UNRELATED notes into one broad drawer — NOT
# a consolidation subject (#43). A shared `functionality: user-preferences` (or
# `feedback`, `general`, …) is a bucket, not a topic two notes should be MERGED
# on; clustering on one alone over-groups distinct subjects. A genuine
# same-subject cluster ALSO shares distinctive name/description tokens, so the
# token-overlap path still surfaces it — only the coarse-tag-ALONE cluster is
# suppressed.
_COARSE_TAGS = frozenset({
    "user-preferences", "user-preference", "preferences", "preference",
    "feedback", "general", "misc", "miscellaneous", "meta", "notes", "note",
    "convention", "conventions", "guideline", "guidelines", "rule", "rules",
    "policy", "policies", "best-practice", "best-practices", "project",
    "reference", "user", "memory",
})


@dataclass
class NoteMeta:
    """Parsed metadata for one memory note (from `memgrep index --markdown`)."""

    tags: frozenset[str] = field(default_factory=frozenset)
    tokens: frozenset[str] = field(default_factory=frozenset)


@dataclass
class ScopeReport:
    """Everything the librarian surfaces for ONE memory scope root.

    Carries the per-scope candidate/integrity findings so the proposal renderer,
    the dedupe fingerprint, and the heartbeat counter all read from one object
    rather than a brittle positional tuple. Aggregation/conflict are the original
    surfacing duties; `shape` (rank 3) and `broken`/`orphans`/`index_sync`
    (rank 4) are the structural-integrity additions. A scope contributes to the
    proposal iff ANY of these is non-empty.
    """

    scope: str
    clusters: dict[str, list[str]] = field(default_factory=dict)
    conflicts: list[tuple[str, str, str]] = field(default_factory=list)
    shape: list[str] = field(default_factory=list)
    broken: list[str] = field(default_factory=list)
    orphans: list[str] = field(default_factory=list)
    index_sync: list[str] = field(default_factory=list)
    one_sided: list[str] = field(default_factory=list)
    #: Pairs that WOULD have been conflict candidates but share a `split-lineage:` — the janitor
    #: itself separated them (TRDD-3QIQ2E6J). Carried as a visible TRACE, never as a finding:
    #: `has_findings` deliberately ignores it, because counting a suppression as a finding would
    #: re-arm the very chore the suppression exists to stop. It is what makes over-suppression
    #: legible — the failure mode of any silencing rule is that it silences too much, and that is
    #: invisible by construction unless the suppressed set is written down somewhere a human reads.
    split_suppressed: list[tuple[str, str, str]] = field(default_factory=list)

    def has_findings(self) -> bool:
        """True iff this scope surfaces ANYTHING (candidate or integrity issue).

        `split_suppressed` is excluded ON PURPOSE — see its own comment.
        """
        return bool(
            self.clusters or self.conflicts or self.shape
            or self.broken or self.orphans or self.index_sync or self.one_sided
        )


def _significant_tokens(*texts: str) -> frozenset[str]:
    """Extract significant lowercase topic tokens from name/description text.

    Lowercases, splits on non-alphanumerics (3+ char runs), drops stopwords.
    Used to cluster notes that share a topic even when they carry no `tags:`
    (the common real-world case for harness-authored notes).
    """
    toks: set[str] = set()
    for text in texts:
        for m in _TOKEN_RE.finditer(text.lower()):
            tok = m.group(0)
            if tok not in _STOPWORDS:
                toks.add(tok)
    return frozenset(toks)


def _word_seq(text: str) -> list[str]:
    """Ordered lowercased alnum tokens of `text`, INCLUDING bare numbers.

    Distinct from `_significant_tokens` (which drops <3-char runs + stopwords and
    returns a set): the contradiction scan needs ORDER (for proximity) and the
    NUMBERS (`3`, `5`) the topic tokenizer discards.
    """
    return _WORD_SEQ_RE.findall(text.lower())


def _tokens_near(seq: list[str], subj: str, window: int) -> frozenset[str]:
    """Every token within `window` tokens of any occurrence of `subj`.

    The shared proximity primitive for BOTH contradiction branches. It exists as one
    function because the two branches drifted apart when they did not: the numeric branch
    anchored its evidence to the shared subject and the antonym branch did not, so the
    latter's false-positive rate scaled with page LENGTH rather than with disagreement
    (janitor#106).
    """
    out: set[str] = set()
    for i, w in enumerate(seq):
        if w == subj:
            lo, hi = max(0, i - window), min(len(seq), i + window + 1)
            out.update(seq[lo:hi])
    return frozenset(out)


# A CLAIM-number ("retries 3", "cap 50") as opposed to a DATE/TIMESTAMP fragment. Memory notes
# are dated by convention — "on 2026-08-02 the arm …" tokenizes to `2026`,`08`,`02` — and treating
# those fragments as claim-numbers manufactured a contradiction out of one note being dated near
# the shared subject (ai-maestro-plugins#14, reproduced on the real pair: {6, 4} vs
# {02, 2026, 08} near "arm" — the second set is a date, not a competing claim). Excluded shapes:
# 4-digit years, zero-padded components (a genuine count is written `2`, never `02`), and ≥6-digit
# runs (timestamps/ids). A real "retries 3× vs 5×" clash uses none of these.
_DATE_SHAPED_NUM_RE = re.compile(r"^(?:(?:19|20)\d\d|0\d|\d{6,})$")


def _claim_numbers(tokens: frozenset[str]) -> frozenset[str]:
    """The CLAIM-numbers among `tokens` — digits that are not date/timestamp fragments.

    Split from the proximity walk so ONE subject-anchored pass (`_tokens_near`) feeds both
    contradiction branches. Merging janitor#106 with ai-maestro-plugins#14 the other way —
    a separate `_numbers_near` doing its own walk — would have re-created the exact drift
    #106 removed: two branches deciding "near the subject" independently, and only one of
    them staying anchored.
    """
    return frozenset(t for t in tokens if t.isdigit() and not _DATE_SHAPED_NUM_RE.match(t))


def _has_contradiction_signal(
    text_a: str, text_b: str, shared_subjects: frozenset[str]
) -> bool:
    """True iff two SAME-SUBJECT notes show a real OPPOSING-CLAIM signal (#35/#38/#43).

    A conflict is more than a shared topic — it needs a contradiction. Two low-FP
    forms are detected, and BOTH are anchored the same way: the opposing evidence
    must sit within `_CONTRA_WINDOW` tokens of the SAME shared subject in each
    note. (1) an ANTONYM split (always/never, enable/disable, …) with one side
    beside the subject in each; (2) a NUMERIC divergence — a different number
    beside the subject in each (the canonical "retries 3×" vs "retries 5×" clash).

    The antonym branch used to test bare set-membership over the WHOLE note, so its
    false-positive rate scaled with page LENGTH rather than with disagreement: two
    long pages that AGREE were reported as contradictory because one said "always"
    somewhere and the other "never" somewhere (janitor#106). The upstream
    `_MIN_TOKEN_JACCARD` gate masks that — but backwards, since a SIMILARITY filter
    admits precisely the long, same-topic pairs where a stray antonym collision is
    most likely and least meaningful. Anchoring fixes the branch instead of hiding
    it, and this docstring previously described only the numeric half. Complementary same-subject
    notes (no antonym, no numeric clash) are NOT a contradiction — they belong to
    the wider aggregation net, not the precise conflict surface. Negation-only
    clashes ("use X" vs "don't use X") are deliberately LEFT to aggregation:
    surfacing them as conflicts would re-introduce the very false positives
    #38/#43 are about (any two co-topic notes where one happens to say "not"), and
    the issues ask conflict to be PRECISE over exhaustive.
    """
    seq_a, seq_b = _word_seq(text_a), _word_seq(text_b)
    for subj in shared_subjects:
        near_a = _tokens_near(seq_a, subj, _CONTRA_WINDOW)
        near_b = _tokens_near(seq_b, subj, _CONTRA_WINDOW)
        for x, y in _ANTONYM_PAIRS:
            if (x in near_a and y in near_b) or (y in near_a and x in near_b):
                return True
        nums_a, nums_b = _claim_numbers(near_a), _claim_numbers(near_b)
        if nums_a and nums_b and nums_a != nums_b:
            return True
    return False


def _read_note_texts(memdir: Path, names: Iterable[str]) -> dict[str, str]:
    """Read each note's raw text for the contradiction scan; unreadable → "".

    Kept as a thin I/O helper so `_conflict_pairs` stays pure (text in, candidates
    out) and unit-testable without a filesystem.
    """
    out: dict[str, str] = {}
    for name in names:
        try:
            out[name] = (memdir / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            out[name] = ""
    return out


# Scope resolution is the shared SSOT in scripts/lib/memory_scopes.py — extracted
# from this detector + memory-maintenance, which carried byte-identical copies (a
# latent divergence bug the moment one was touched; TRDD-87935f21 priority #2).
# The librarian runs SEPARATELY per scope (it NEVER clusters or surfaces a conflict
# ACROSS scopes — a local note and a project note are intentionally different
# layers); the private alias keeps the one call site (_resolve_scope_dirs())
# unchanged. LOCAL is always first so the reorg proposal lands in it.
_resolve_scope_dirs = memory_scopes.resolve_scope_dirs


def _find_memgrep() -> str | None:
    """Resolve the memgrep binary (env override → PATH → cargo bin), else None.

    Mirrors user_mem_lib.find_memgrep so the detector and the rest of the memory
    subsystem agree on where the engine lives. Returns None when nothing
    resolves — the caller then no-ops silently.
    """
    override = os.environ.get("MEMGREP_BIN")
    if override and Path(override).exists():
        return override
    found = shutil.which("memgrep")
    if found:
        return found
    cargo_bin = Path(os.environ.get("HOME") or os.path.expanduser("~")) / ".cargo" / "bin" / "memgrep"
    if cargo_bin.exists():
        return str(cargo_bin)
    return None


def _run_memgrep(binary: str, args: list[str], memdir: Path) -> str | None:
    """Run `memgrep <args> <memdir>` and return stdout, or None on any failure.

    Bounded by a 30s timeout (scaled by `state.timeout_scale()` — 1.0 in
    production, so this is byte-identical there). Every sibling subprocess
    seam in this codebase (`state.run_subprocess`, `agentlens_probe.probe_json`)
    already scales this way; this one was missed, and it is exactly the
    TRDD-7NSRD8OV shape: this detector runs as a SUBPROCESS spawned by its own
    tests, so the conftest in-process Popen patch never reaches this call —
    only the env-var half does, and only if the call actually reads it. Under
    suite load a bare 30s ceiling expires, `_run_memgrep` fails open (returns
    None), and `reindex`/`index --markdown` silently never ran — read as a
    detector logic bug in code that is otherwise correct.

    Never raises — a memgrep failure (missing binary, crash, timeout)
    degrades the detector to a silent no-op rather than crashing the
    heartbeat.
    """
    try:
        proc = subprocess.run(
            [binary, *args, str(memdir)],
            capture_output=True,
            text=True,
            timeout=30 * state.timeout_scale(),
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        _memgrep_failures.append(args[0])
        return None
    if proc.returncode != 0:
        _memgrep_failures.append(args[0])
        state.log_line("memory-librarian", f"memgrep {' '.join(args)} exited {proc.returncode}")
        return None
    return proc.stdout


def _basename(path_token: str) -> str:
    """Normalise a memgrep-emitted path (`./foo.md`, `foo.md`, `a/foo.md`) to a basename."""
    return Path(path_token.strip()).name


def _rel_token(path_token: str, memdir: Path) -> str:
    """Normalise a memgrep-emitted path token to a memdir-RELATIVE posix path.

    F20 (wikimem audit 2026-07-07): keying notes/links on BASENAMES collided the
    moment pages lived in subdirectories — and the coexistence harvest mirrors a
    buffer note into `wikimem/<same-name>.md`, so a basename key made the mirror and
    its buffer twin the SAME entry (the contradiction scan then read the wrong —
    or an empty — body via `memdir / basename`). The rel path is unique per note
    and `memdir / rel` reads the right file. Handles both relative (`./wikimem/x.md`)
    and absolute tokens (memgrep echoes the root it was handed, which the
    librarian passes absolute)."""
    p = Path(path_token.strip())
    try:
        return p.relative_to(memdir).as_posix()
    except ValueError:
        return p.as_posix()


def _owned_note(path_token: str, memdir: Path) -> bool:
    """True iff a memgrep-emitted path is a note THIS memory root owns.

    `memory_scopes.is_note_file` is path-only, so it accepts a symlink whose target lives in
    another scope. memgrep walks the root and emits that symlink as an ordinary page, which made
    a PROJECT page published into USER memory read as a USER page: its legal PROJECT-to-PROJECT
    links were reported as downward links to remove, and its orphan and one-sided findings were
    repeated here. A page belongs to its real home scope alone, the rule that
    `memory_scopes.iter_note_files` already applies through escapes_root. So every parser of
    memgrep output that reports on the links a page holds must apply it at the source.
    """
    p = Path(path_token.strip())
    if not memory_scopes.is_note_file(p):
        return False
    absolute = p if p.is_absolute() else memdir / p
    return not memory_scopes.escapes_root(absolute, memdir)


def _slug_words(note_basename: str) -> str:
    """Topic words from a note's filename stem (`feedback_oauth_rotator` → words).

    The harness names notes `<type>_<topic-words>.md`; the stem is a rich,
    always-present topic source even when the note carries no `tags:`. Splitting
    on `_`/`-` and feeding the result through the token extractor (which drops
    the `feedback`/`reference`/… type prefixes via the stopword list) recovers
    the topic. Returned space-joined so the caller can tokenise it uniformly.
    """
    stem = note_basename[:-3] if note_basename.endswith(".md") else note_basename
    return stem.replace("_", " ").replace("-", " ")


def _parse_index(stdout: str, memdir: Path) -> dict[str, NoteMeta]:
    """Parse `memgrep index --markdown` → {memdir-relative path: NoteMeta(tags, tokens)}.

    Skips non-note files (proposal / loaded index / generated index) and any
    note whose path lands inside the user-mem subdir (defence-in-depth — we also
    don't pass user-mem to memgrep, but a future memgrep that recursed could
    otherwise leak it). `tokens` are the significant words of the note's
    filename stem + `summary:` (description), so a tagless note still clusters
    by topic-word overlap — the common real-world case.

    F20: keyed on the memdir-RELATIVE path (`_rel_token`), never the basename —
    a nested `wikimem/foo.md` used to flatten to `foo.md`, so `_read_note_texts`
    read the WRONG path (empty body for every wiki note in the contradiction
    scan) and a harvest mirror collided with its same-named buffer twin.
    """
    notes: dict[str, NoteMeta] = {}
    current: str | None = None
    for raw in stdout.splitlines():
        block = _BLOCK_RE.match(raw)
        if block:
            token = block.group("path")
            # SSOT note test on the FULL token: rejects the index/proposal files
            # AND any path that recursed into the PRIVATE user-mem/ store (defence
            # in depth — we also never pass user-mem to memgrep).
            if not _owned_note(token.strip(), memdir):
                current = None
                continue
            current = _rel_token(token, memdir)
            # Seed tokens from the filename stem immediately (always available);
            # the summary: line (if any) augments them below.
            notes.setdefault(current, NoteMeta(tokens=_significant_tokens(_slug_words(_basename(token)))))
            if len(notes) >= _MAX_NOTES:
                break
            continue
        if current is None:
            continue
        tm = _TAGS_RE.match(raw)
        if tm:
            tags = frozenset(
                t.strip().lower()
                for t in tm.group("tags").split(",")
                if t.strip()
            )
            notes[current].tags = tags
            continue
        sm = _SUMMARY_RE.match(raw)
        if sm:
            extra = _significant_tokens(sm.group("summary"))
            notes[current].tokens = notes[current].tokens | extra
    return notes


def _parse_links(stdout: str, memdir: Path) -> set[frozenset[str]]:
    """Parse `memgrep links` → set of undirected linked rel-path pairs (F20).

    Each `A -> B` line yields the unordered pair {A, B}. A pair is considered
    "already cross-linked" if EITHER direction appears (a single tangential
    link to the canonical page is enough to satisfy the wiki invariant).
    Keyed on memdir-relative paths so the pairs match `_parse_index`'s keys
    for nested (`wikimem/`) notes too.
    """
    pairs: set[frozenset[str]] = set()
    for raw in stdout.splitlines():
        m = _LINK_RE.match(raw)
        if not m:
            continue
        a = _rel_token(m.group("from"), memdir)
        b = _rel_token(m.group("to"), memdir)
        if a == b:
            continue
        pairs.add(frozenset((a, b)))
    return pairs


def _parse_links_directed(stdout: str, memdir: Path) -> set[tuple[str, str]]:
    """Parse `memgrep links` → DIRECTED (from, to) rel-path pairs, notes only.

    The undirected `_parse_links` deliberately collapses direction (a single
    tangential link satisfies the cross-link invariant for clustering). The LINK
    LAW check (every link bidirectional — wikimem-model, TRDD-bc16d602) needs the
    direction preserved, so this variant keeps (from, to) ordered. Non-note
    endpoints (MEMORY.md, the proposal, the generated index) are excluded — the
    index legitimately links one-way. Self-links are dropped.
    """
    pairs: set[tuple[str, str]] = set()
    for raw in stdout.splitlines():
        m = _LINK_RE.match(raw)
        if not m:
            continue
        a = _rel_token(m.group("from"), memdir)
        b = _rel_token(m.group("to"), memdir)
        # WHY both ends by ownership (janitor#424): the links OUT of a page another scope owns are dropped, so a link
        # INTO it kept here would never find its back-link and would read as one-sided even when reciprocated.
        if a == b or not _owned_note(a, memdir) or not _owned_note(b, memdir):
            continue
        pairs.add((a, b))
    return pairs


_ORPHAN_STUB = """# Memory reorg proposal — MOVED

This file is an ORPHAN from an older ai-maestro-janitor, which wrote one proposal into EVERY
memory scope root. The librarian now writes a SINGLE proposal, into **your own reading session's
LOCAL scope root** — not this file, and not any single absolute path recorded here: this notice
is shared verbatim by every project that reads this scope, so a literal path would be correct for
only the one project that happened to write it and wrong for every other reader (janitor#243).

Read your own LOCAL scope root's `{name}` instead:

    ~/.claude/projects/<your-project-slug>/memory/{name}

**Nothing updates this copy**, so whatever it used to contain described the corpus as it was on
the day that older version last ran — findings long since fixed still read as current. That is
worse than an empty file: a reader cannot tell a resolved finding from a live one, and the
resolved ones vastly outnumber the live ones over time.

Measured when this was found (janitor#195): the orphaned USER-scope copy still listed 22
one-sided-link findings, of which a fresh run of the same code produced **zero** — every one had
been reciprocated in the 22 days since it was written.

Its content has been replaced by this notice rather than deleted, so nothing is lost: the
proposal is a GENERATED artifact (regenerated on the next librarian run), never a memory note.
"""


def _redirect_orphaned_proposals(
    scopes: list[tuple[str, Path]], local_memdir: Path
) -> list[Path]:
    """Replace a stale proposal left in a NON-local scope root with a redirect notice.

    An older version wrote one proposal per scope root; the current one writes a single file
    into LOCAL. The other copies were never removed and nothing refreshes them, so they sit
    there indefinitely presenting resolved findings as current — which is how janitor#195 came
    to report 22 link findings that a fresh run of the same code does not produce.

    A stale generated artifact is worse than a missing one: it is indistinguishable from a live
    report, so it spends a reader's attention on work already done and, worse, trains them to
    discount the whole file — including the findings that ARE real.

    Content is REPLACED, never deleted. The proposal is generated (the next run recreates the
    live one) and is explicitly not a memory note, but it sits inside a memory STORE, and
    nothing in a memory store gets removed by a routine sweep.
    """
    redirected: list[Path] = []
    for _scope, memdir in scopes:
        if memdir == local_memdir:
            continue
        path = memdir / PROPOSAL_NAME
        if not path.is_file():
            continue
        stub = _ORPHAN_STUB.format(name=PROPOSAL_NAME)
        try:
            if path.read_text(encoding="utf-8", errors="replace") == stub:
                continue  # already redirected — no churn on a stable corpus
            state.atomic_write(path, stub)
            redirected.append(path)
            state.log_line("memory-librarian", f"redirected orphaned proposal: {path}")
        except OSError as exc:
            state.log_line("memory-librarian", f"could not redirect {path}: {exc}")
    return redirected


def _collect_one_sided_findings(directed: set[tuple[str, str]]) -> list[str]:
    """The LINK LAW audit: every wikimem link must be bidirectional.

    For each directed note→note link (a, b) with no reverse (b, a), surface a
    rank-4 finding telling the agent which back-link to add. The janitor never
    edits the page itself — like every librarian duty this is a surfaced
    candidate for an agent's conscious backfill (typically: add `[[a]]` to b's
    `## Applies to` / `## Governed by` / `## See also`, whichever side of the
    edge b is). Sorted + capped for a stable proposal fingerprint.
    """
    findings = [
        f"`{a}` links [[{b}]] but `{b}` has no back-link to `{a}` "
        "(the link law: every link is bidirectional — add the reciprocal)"
        for (a, b) in directed
        if (b, a) not in directed
    ]
    return sorted(findings)[:_MAX_LINK_FINDINGS]


def _tag_clusters(notes: dict[str, NoteMeta]) -> dict[str, list[str]]:
    """Group notes by shared frontmatter tag → {tag: [sorted note basenames]}.

    A cluster is a tag carried by ≥2 notes. A tag carried by a single note is
    not a consolidation topic. An over-broad tag (carried by > _MAX_CLUSTER_SIZE
    notes) is dropped — it is a project-wide label, not a wiki topic, and would
    produce a useless mega-cluster. A COARSE category tag (`_COARSE_TAGS`, e.g.
    `user-preferences`) is skipped entirely (#43): a broad filing drawer is not a
    subject two notes should be merged on — a genuine same-subject cluster still
    surfaces via the token-overlap path.
    """
    by_tag: dict[str, list[str]] = {}
    for note, meta in notes.items():
        for tag in meta.tags:
            if tag in _COARSE_TAGS:
                continue
            by_tag.setdefault(tag, []).append(note)
    clusters: dict[str, list[str]] = {}
    for tag, members in by_tag.items():
        uniq = sorted(set(members))
        if 2 <= len(uniq) <= _MAX_CLUSTER_SIZE:
            clusters[tag] = uniq
    return clusters


def _distinctive_token_sets(notes: dict[str, NoteMeta]) -> dict[str, frozenset[str]]:
    """Per-note tokens with the corpus-GENERIC ones removed (issue #35).

    A token is GENERIC when its document-frequency (how many notes contain it)
    exceeds `_GENERIC_DF = max(_GENERIC_DF_FLOOR, ceil(n * _GENERIC_DF_RATIO))`.
    Removing generic tokens before edge-formation stops a shared domain THEME word
    from transitively collapsing distinct subtopics into one cluster: a token
    shared across a would-be cluster of K notes has df ≥ K, so any cluster bigger
    than `_GENERIC_DF` loses its common tokens and breaks apart, while a genuine
    2-4 note duplicate (distinctive tokens, df ≤ the floor) still forms.
    """
    n = len(notes)
    if n == 0:
        return {}
    df: dict[str, int] = {}
    for meta in notes.values():
        for tok in meta.tokens:
            df[tok] = df.get(tok, 0) + 1
    generic_df = max(_GENERIC_DF_FLOOR, math.ceil(n * _GENERIC_DF_RATIO))
    return {
        name: frozenset(t for t in meta.tokens if df[t] <= generic_df)
        for name, meta in notes.items()
    }


def _token_clusters(
    notes: dict[str, NoteMeta],
    already_clustered: set[str],
) -> dict[str, list[str]]:
    """Group notes into CONNECTED COMPONENTS of the "shares ≥N topic-tokens" graph.

    This is the path that makes the detector fire on real harness-authored notes
    (which carry name+description but usually no `tags:`). An edge joins two notes
    that share ≥ _MIN_SHARED_TOKENS significant tokens; notes are then grouped
    into the connected components of that graph (union-find), so each real topic
    is ONE cluster — not one bucket per token-subset (which over-fragments a
    single topic into dozens of near-duplicate pairs).

    A component is then REDUCED to its coherent core (`_coherent_core`), because
    connectivity is transitive but "same subject" is not: A-B share two tokens and
    B-C share two OTHER tokens, so union-find fuses A-B-C even though A and C share
    nothing at all. The pair bar (≥ _MIN_SHARED_TOKENS) is enforced on every EDGE,
    so it must also be enforced on the GROUP — a cluster claims all its members
    share a topic, and the only honest evidence for that claim is the strict
    intersection.

    `already_clustered` carries the notes a tag-cluster already covers — a note
    in a strong tag cluster is not re-surfaced via the weaker token path, so the
    proposal does not double-list the same group. O(n²) over a `_MAX_NOTES`-capped
    n; cheap.
    """
    distinctive = _distinctive_token_sets(notes)
    items = [
        (name, meta)
        for name, meta in sorted(notes.items())
        if name not in already_clustered and len(distinctive[name]) >= _MIN_SHARED_TOKENS
    ]
    n = len(items)
    if n < 2:
        return {}

    # Union-find over note indices.
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    for i in range(n):
        toks_i = distinctive[items[i][0]]
        for j in range(i + 1, n):
            if len(toks_i & distinctive[items[j][0]]) >= _MIN_SHARED_TOKENS:
                union(i, j)

    # Collect components.
    comps: dict[int, list[int]] = {}
    for idx in range(n):
        comps.setdefault(find(idx), []).append(idx)

    clusters: dict[str, list[str]] = {}
    for members_idx in comps.values():
        if len(members_idx) < 2:
            continue
        core = _coherent_core(items, members_idx)
        if not (2 <= len(core) <= _MAX_CLUSTER_SIZE):
            continue
        members = sorted(items[k][0] for k in core)
        clusters[_shared_topic_label(items, core)] = members
    return clusters


def _shared_topic(items: list[tuple[str, NoteMeta]], members_idx: Sequence[int]) -> frozenset[str]:
    """The tokens EVERY member carries — the only honest topic a group can claim.

    Uses the FULL token set, not the df-gated `distinctive` one used for edges: a
    token common to all K members has df ≥ K, so on a small corpus the df gate
    would strip exactly the token a genuine K-member cluster is built on.
    """
    common: frozenset[str] = items[members_idx[0]][1].tokens
    for k in members_idx[1:]:
        common = common & items[k][1].tokens
    return common


def _shared_topic_label(items: list[tuple[str, NoteMeta]], members_idx: Sequence[int]) -> str:
    """Topic label for a coherent group: the tokens shared by ALL of its members."""
    return "+".join(sorted(_shared_topic(items, members_idx))[:4])


def _coherent_core(items: list[tuple[str, NoteMeta]], members_idx: list[int]) -> list[int]:
    """Reduce a connected component to the largest subset that ALL share a topic.

    Connectivity is transitive; "same subject" is not. A hub note that touches many
    subjects bridges unrelated pages into one component — the failure the janitor's
    own consumers measured (#140): a 4-note "cluster" whose label was carried in
    full by ONE member and by a single word each for two others, dispatched to a
    ~190k-token agent that could only ever answer "nothing to merge".

    Returning the whole component when it shares nothing is the bug; returning
    NOTHING would be an over-correction, because one topic-spanning page would then
    silence clustering for the entire scope. So peel instead: for each token, the
    members carrying it form a candidate subset, kept only when those members'
    strict intersection still clears the same ≥ _MIN_SHARED_TOKENS bar every edge
    had to clear. The largest surviving subset is the component's real topic.

    Ties break on the sorted member list so the same corpus always yields the same
    proposal — an unstable label would re-open a candidate a curator already
    adjudicated.
    """
    if len(_shared_topic(items, members_idx)) >= _MIN_SHARED_TOKENS:
        return members_idx  # already coherent — the common case, unchanged

    best: list[int] = []
    best_key: tuple[str, ...] = ()
    seen: set[frozenset[int]] = set()
    for tok in sorted({t for k in members_idx for t in items[k][1].tokens}):
        subset = [k for k in members_idx if tok in items[k][1].tokens]
        if len(subset) < 2 or frozenset(subset) in seen:
            continue
        seen.add(frozenset(subset))
        if len(_shared_topic(items, subset)) < _MIN_SHARED_TOKENS:
            continue
        key = tuple(sorted(items[k][0] for k in subset))
        if len(subset) > len(best) or (len(subset) == len(best) and key < best_key):
            best, best_key = subset, key
    return best


def _build_clusters(notes: dict[str, NoteMeta]) -> dict[str, list[str]]:
    """All same-topic clusters: tag-based (primary) + token-overlap (fallback).

    Tags are the strongest topic signal; the token-overlap path catches the
    tagless real-world notes. A note already covered by a tag cluster is not
    re-listed by the token path (it would double-count the same group). Returns
    {topic-label: [sorted note basenames]}, topic-label being a tag name or a
    `+`-joined shared-token set.
    """
    tag_based = _tag_clusters(notes)
    covered = {note for members in tag_based.values() for note in members}
    token_based = _token_clusters(notes, covered)
    # Tag clusters win on label collision (unlikely — a tag label has no `+`).
    merged = dict(token_based)
    merged.update(tag_based)
    return merged


def _token_jaccard(meta_a: NoteMeta, meta_b: NoteMeta) -> float:
    """Overall token similarity of two notes: |A ∩ B| / |A ∪ B| over their FULL token sets.

    Deliberately NOT the distinctive-filtered sets the edge is formed from. The question the
    df filter answers is "is this token generic?"; the question here is "are these two notes
    broadly about the same thing?", and dropping the shared generic tokens before measuring
    overlap would discard exactly the evidence that answers it. Two empty notes score 0."""
    a, b = set(meta_a.tokens), set(meta_b.tokens)
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _conflict_pairs(
    notes: dict[str, NoteMeta],
    linked: set[frozenset[str]],
    note_texts: dict[str, str],
) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    """SAME-SUBJECT note pairs with an actual CONTRADICTION → `(conflicts, split_suppressed)`.

    A conflict CANDIDATE requires BOTH (issues #35/#38/#43):
      * the two notes are the SAME SUBJECT — they share ≥ _MIN_SHARED_TOKENS
        DISTINCTIVE (low-df) name/description tokens. A merely shared tag (even a
        specific one) or a generic domain keyword is NOT enough: co-membership in
        a topic bucket is not a contradiction. The OLD shared-tag trigger is
        exactly what flagged two distinct `user-preferences` notes as
        "conflicting" (#38/#43) and two complementary cpv notes (#35) — removed.
      * an actual OPPOSING-CLAIM signal (`_has_contradiction_signal`: an antonym
        split, or a different number about the same subject). Two complementary
        same-subject notes are NOT a conflict — they are an aggregation candidate,
        surfaced by the wider net.

    Derived from the DIRECT same-subject relation (not transitive cluster
    membership): a chain A-B-C where A and C share nothing directly must not flag
    A vs C. An already-cross-linked pair (the wiki invariant working as intended)
    is excluded. Bounded by `_MAX_PAIRS_LISTED`.

    A pair sharing a `split-lineage:` id is diverted to the SECOND list instead of the first
    (TRDD-3QIQ2E6J): the janitor's own split produced both pages, so they share vocabulary by
    construction and re-judging them costs ~221k tokens to reach the same "no" every time.

    The diversion is the LAST test, after every other gate has already agreed the pair is a
    genuine conflict candidate. That ordering is the point of the second list: it holds exactly
    the pairs that WOULD have been reported, so its length is an honest measure of what this rule
    silences. Testing lineage first would be cheaper and would fill the trace with pairs that were
    never candidates anyway — an over-suppression counter that always reads zero.
    """
    distinctive = _distinctive_token_sets(notes)
    names = sorted(notes)
    seen: set[frozenset[str]] = set()
    out: list[tuple[str, str, str]] = []
    suppressed: list[tuple[str, str, str]] = []
    for i in range(len(names)):
        name_i = names[i]
        for j in range(i + 1, len(names)):
            name_j = names[j]
            pair = frozenset((name_i, name_j))
            if pair in seen or pair in linked:
                continue
            shared_tokens = distinctive[name_i] & distinctive[name_j]
            if len(shared_tokens) < _MIN_SHARED_TOKENS:
                continue  # not the same subject — a shared tag alone is not a conflict
            if _token_jaccard(notes[name_i], notes[name_j]) < _MIN_TOKEN_JACCARD:
                continue  # intersects twice but is not broadly similar — a shared DOMAIN
            if not _has_contradiction_signal(
                note_texts.get(name_i, ""), note_texts.get(name_j, ""), shared_tokens
            ):
                continue  # same subject but COMPLEMENTARY → aggregation, not conflict
            seen.add(pair)
            topic = "+".join(sorted(shared_tokens)[:4])
            if memory_split_lineage.same_split(
                note_texts.get(name_i, ""), note_texts.get(name_j, "")
            ):
                if len(suppressed) < _MAX_PAIRS_LISTED:
                    suppressed.append((name_i, name_j, topic))
                continue  # one split emitted both — not a conflict to re-litigate
            out.append((name_i, name_j, topic))
            if len(out) >= _MAX_PAIRS_LISTED:
                return out, suppressed
    return out, suppressed


def _split_frontmatter(text: str) -> tuple[list[str], list[str]]:
    """Split a note into (frontmatter-lines, body-lines).

    The frontmatter is the leading `---`…`---` block (YAML). A note with no
    leading `---` has an empty frontmatter and the whole text is body. Returns
    line lists (no trailing newlines) so the callers can regex per line cheaply.
    Bounded by `_MAX_NOTE_LINES` so a pathological file can't blow up the scan.
    """
    lines = text.splitlines()[:_MAX_NOTE_LINES]
    if not lines or lines[0].strip() != "---":
        return [], lines
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines[1:i], lines[i + 1 :]
    # Opened but never closed → treat the whole thing as frontmatter (malformed;
    # the missing-key check below will still flag it if name/description absent).
    return lines[1:], []


def _lessons_span(body_lines: list[str]) -> tuple[int, int]:
    """`(start, end)` line indices of the `## Notes and lessons learned` section.

    `start` is the heading line itself; `end` is the first line of the NEXT
    heading at the same or a shallower level (or `len(body_lines)` when the
    section runs to EOF). Returns `(-1, -1)` when the section is absent.

    This exists so the footnote check can tell a standalone LESSON ATOM from a
    stray definition adrift in the body (issue #115 FP 1) — inside the section a
    def with no inline reference is the MANDATED shape, outside it, it is a
    botched correction. `end` is needed and not merely `start`: without it a
    later section's stray def would inherit the exemption.
    """
    start = next((i for i, ln in enumerate(body_lines) if _LESSONS_SECTION_RE.match(ln)), -1)
    if start < 0:
        return -1, -1
    m = _HEADING_RE.match(body_lines[start])
    level = len(m.group("hashes")) if m else 2
    for i in range(start + 1, len(body_lines)):
        nxt = _HEADING_RE.match(body_lines[i])
        if nxt and len(nxt.group("hashes")) <= level:
            return start, i
    return start, len(body_lines)


def _mask_inline_code(raw: str) -> str:
    """Replace every backtick-delimited inline-code span with same-length spaces.

    Mirrors memgrep's `mask_inline_code` (memory.rs) so a literal `` `[^N]` `` in
    prose — e.g. "see `[^5]` on the target page", a cross-page pointer — is not
    mistaken for a live footnote reference (issue #187). The fenced-block case is
    already handled by the caller's fence strip; this covers the inline case. A
    simple per-line toggle: inline code never spans lines in markdown, unlike a
    fence or an HTML comment.
    """
    out_chars: list[str] = []
    in_code = False
    for ch in raw:
        if ch == "`":
            in_code = not in_code
            out_chars.append(" ")
        elif in_code:
            out_chars.append(" ")
        else:
            out_chars.append(ch)
    return "".join(out_chars)


def _mask_html_comment(raw: str, in_comment: bool) -> tuple[str, bool]:
    """Replace HTML-comment content (`<!-- … -->`, which may SPAN MULTIPLE LINES)
    with same-length spaces, mirroring memgrep's `mask_html_comment` (janitor#173):
    the mandatory landing-zone comment under `## Notes and lessons learned`
    (`<!-- standing landing zone for [^N] correction lessons; none yet -->`)
    carries a literal `[^N]` that must never register as a live reference.

    `in_comment` is the open/close state carried in from the PREVIOUS line — the
    caller MUST feed every line through this in source order, even one it will
    otherwise discard (e.g. a fenced-code line), or a comment that opens/closes
    around the skipped line desyncs the cross-line state for the rest of the
    file. Returns `(masked_line, new_in_comment_state)`.
    """
    out: list[str] = []
    rest = raw
    while True:
        if in_comment:
            idx = rest.find("-->")
            if idx == -1:
                out.append(" " * len(rest))
                return "".join(out), True
            out.append(" " * (idx + 3))
            rest = rest[idx + 3 :]
            in_comment = False
        else:
            idx = rest.find("<!--")
            if idx == -1:
                out.append(rest)
                return "".join(out), False
            out.append(rest[:idx])
            out.append("    ")
            rest = rest[idx + 4 :]
            in_comment = True


def _scan_page_shape(note: str, text: str) -> list[str]:
    """Per-note structural-integrity checks → list of one-line issue strings.

    Reads a note's RAW text (NOT memgrep's index output — that is unreliable for
    frontmatter presence, verified live). Checks, per TRDD-c77dae09 + the audit
    rank-3 proposal:
      (a) missing `## Notes and lessons learned` section (the mandatory standing
          landing zone for an incoming memory's lessons — uniform corpus shape);
      (b) unresolved footnotes — a body `[^N]` with no `[^N]:` definition, and a
          dangling `[^N]:` definition no body references (memgrep silently
          ignores BOTH — verified live — so a botched correction/move leaves a
          broken reference that never surfaces). Scanned with fenced blocks,
          inline code spans, and HTML comments all masked to literal-text
          (issue #187/#173) — a `[^N]` quoted for documentation, in any of those
          three contexts, is not a live reference;
      (c) frontmatter missing `description` or `name` (the recall-load-bearing
          keys — a note with no `description` is unrecallable-by-symptom);
      (d) missing `ocd`/`lmd` per-element dates (ADVISORY — older notes predate
          the convention; flagged `(advisory)` so it is visibly lower-severity);
      (e) wikimem (TRDD-bc16d602): a `tier: hub` page missing `globs:` — the
          file→functionality map RECALL Entry A depends on. Exempt: a
          `type: overview` hub (the SessionStart-seeded scope entry point,
          janitor#129) indexes a memory SCOPE, not a functionality, so it has
          no file set to name (janitor#243);
      (f) wikimem: a `tier: component` page carrying `## Applies to` — components
          RECEIVE only; the radiating ray-list is general-page-only. A page with
          NO tier is a plain flat note and is exempt from (e)/(f).
    Returns [] for a perfectly-shaped note.
    """
    fm_lines, body_lines = _split_frontmatter(text)
    # Drop fenced-code content from EVERY body scan below (lessons section,
    # footnotes, the radiating-heading check): a fenced doc EXAMPLE showing a
    # heading or a `[^N]` must never satisfy or violate a shape rule. memgrep's
    # AST parser already excludes fences from the LINK graph; this keeps the
    # line-wise shape scan consistent with it (simulation S10b).
    #
    # `footnote_lines` is the SAME fence-stripped set, additionally masked for
    # inline code and HTML comments — literal-text contexts the footnote scan
    # alone must ignore (issue #187/#173; the other checks below don't need this,
    # a heading or a section marker inside backticks/a comment is not their
    # concern). Every line is fed through `_mask_html_comment` BEFORE the fence
    # check, even one about to be dropped as fenced, so a comment opening/closing
    # around a skipped fenced line cannot desync the cross-line `in_html_comment`
    # state — mirroring memgrep's own masking order (memory.rs,
    # `footnote_integrity_violations`).
    stripped: list[str] = []
    footnote_lines: list[str] = []
    in_fence = False
    in_html_comment = False
    for ln in body_lines:
        comment_masked, in_html_comment = _mask_html_comment(ln, in_html_comment)
        if _FENCE_RE.match(ln):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        stripped.append(ln)
        footnote_lines.append(_mask_inline_code(comment_masked))
    body_lines = stripped
    issues: list[str] = []

    # (c) frontmatter key presence. Accept the documented aliases so an older
    # note using `created:`/`updated:` is not falsely flagged for ocd/lmd.
    fm_keys: set[str] = set()
    fm_keys_any_depth: set[str] = set()
    for ln in fm_lines:
        m = _FM_KEY_RE.match(ln)
        if m:
            fm_keys.add(m.group("key").lower())
        m_any = _FM_KEY_ANY_DEPTH_RE.match(ln)
        if m_any:
            fm_keys_any_depth.add(m_any.group("key").lower())
    for required in ("name", "description"):
        if required not in fm_keys:
            issues.append(f"{note}: frontmatter missing `{required}`")

    # (a) mandatory lessons section anywhere in the body.
    has_section = any(_LESSONS_SECTION_RE.match(ln) for ln in body_lines)
    if not has_section:
        issues.append(f"{note}: missing `## Notes and lessons learned` section")

    # (b) footnote integrity over the body (refs) vs the whole note (defs — a def
    # only ever appears under the lessons section, which is in the body, but scan
    # the whole text to be robust to layout). A def line ALSO contains the `[^N]`
    # ref shape, so collect defs first and subtract them from the ref scan.
    # Scanned over `footnote_lines` (inline-code and HTML-comment masked), never
    # `body_lines` directly, so a `[^N]` quoted in prose or in the mandatory
    # landing-zone comment cannot register as a live ref or def (issue #187/#173).
    def_ns = {m.group("n") for ln in footnote_lines for m in [_FOOTNOTE_DEF_RE.match(ln)] if m}
    ref_ns: set[str] = set()
    for ln in footnote_lines:
        if _FOOTNOTE_DEF_RE.match(ln):
            continue  # the `[^N]:` on a def line is the definition, not a ref
        for m in _FOOTNOTE_REF_RE.finditer(ln):
            ref_ns.add(m.group("n"))
    undefined = sorted(ref_ns - def_ns, key=int)
    if undefined:
        joined = ", ".join(f"[^{n}]" for n in undefined)
        issues.append(f"{note}: footnote ref(s) with no definition: {joined}")
    # The def→ref direction is only a defect OUTSIDE the lessons section (issue
    # #115 FP 1). A lesson is an ATOM, not a footnote to prose: the protocol
    # mandates the `## Notes and lessons learned` section on every page and
    # specifies the lesson as a standalone `[^N]: [id:…] DO NOT … BECAUSE …`
    # entry, deliberately NOT cited inline — the body states the current truth
    # and the lesson records the superseded error. So an uncited def in that
    # section is the CORRECT shape, and flagging it fired on essentially every
    # well-formed page. memgrep's own lint agrees: it rates the same condition
    # INFO with a conditional wording, not a defect. Outside the section an
    # uncited def is still a real leftover (a botched correction or move).
    lessons_start, lessons_end = _lessons_span(body_lines)
    # `footnote_lines` is index-aligned with `body_lines` (both built in the same
    # loop, skipping the same fenced lines together), so `lessons_span`'s indices
    # apply unchanged.
    stray_defs = {
        m.group("n")
        for i, ln in enumerate(footnote_lines)
        for m in [_FOOTNOTE_DEF_RE.match(ln)]
        if m and not (lessons_start <= i < lessons_end)
    }
    undefinedref = sorted((def_ns - ref_ns) & stray_defs, key=int)
    if undefinedref:
        joined = ", ".join(f"[^{n}]" for n in undefinedref)
        issues.append(
            f"{note}: footnote def(s) never referenced, outside the lessons "
            f"section: {joined}"
        )

    # (d) per-element dates — advisory (older notes predate the convention).
    # Depth-tolerant: a harness/normalizer write-path nests ocd/lmd under
    # `metadata:` (`metadata.ocd`) instead of top-level, so a top-level-only
    # check false-flagged every freshly-created note as "missing ocd/lmd" (#33).
    # The date is present wherever it sits — only its presence matters here.
    if "ocd" not in fm_keys_any_depth and "created" not in fm_keys_any_depth:
        issues.append(f"{note}: frontmatter missing `ocd` date (advisory)")
    if "lmd" not in fm_keys_any_depth and "updated" not in fm_keys_any_depth:
        issues.append(f"{note}: frontmatter missing `lmd` date (advisory)")

    # (e)/(f) wikimem tier shape (TRDD-bc16d602). No tier ⇒ a plain flat note,
    # exempt — the wiki is additive and old notes stay valid.
    tier = next(
        (m.group("tier") for ln in fm_lines for m in [_FM_TIER_RE.search(ln)] if m),
        None,
    )
    page_type = next(
        (m.group("type") for ln in fm_lines for m in [_FM_TYPE_RE.search(ln)] if m),
        None,
    )
    if (
        tier == "hub"
        and page_type != "overview"
        and not any(_FM_GLOBS_RE.search(ln) for ln in fm_lines)
    ):
        issues.append(
            f"{note}: hub page missing `globs:` (the file→functionality map — wikimem)"
        )
    if tier == "component" and any(_APPLIES_TO_RE.match(ln) for ln in body_lines):
        issues.append(
            f"{note}: component page must not radiate — `## Applies to` is "
            "general-page-only (wikimem: components receive via `## Governed by`)"
        )

    return issues


def _collect_shape_findings(memdir: Path) -> list[str]:
    """Run `_scan_page_shape` over every NOTE in one scope root → issue lines.

    Notes only, RECURSIVELY (F20): the scan routes through the SSOT
    `memory_scopes.iter_note_files`, which excludes the non-note files
    (MEMORY.md, the proposals, the generated index) and never enters
    `user-mem/` / `.memgrep/` / `.maint-staging/`. Findings are labeled by the
    memdir-relative path so nested `wikimem/` pages are unambiguous. Sorted scan
    order keeps the proposal/fingerprint stable. Capped at
    `_MAX_SHAPE_FINDINGS`. A note we cannot read is skipped (never crashes).
    """
    findings: list[str] = []
    # F20 (wikimem audit 2026-07-07): recurse via the SSOT scan — the top-level
    # iterdir left every curated `wikimem/` page (exactly what the coexistence
    # harvest produces) shape-unchecked forever. iter_note_files already excludes
    # user-mem/.memgrep/.maint-staging and the non-note files.
    for path in memory_scopes.iter_note_files(memdir):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        findings.extend(_scan_page_shape(path.relative_to(memdir).as_posix(), text))
        if len(findings) >= _MAX_SHAPE_FINDINGS:
            return findings[:_MAX_SHAPE_FINDINGS]
    return findings


@dataclass
class CorpusIndex:
    """Where every slug LIVES and who REFERENCES it, across ALL scope roots.

    The librarian asks memgrep about one root at a time (the per-scope invariant
    of TRDD-c77dae09 — a LOCAL note and a USER note are different layers and must
    never be clustered together). That is right for CLUSTERING and wrong for
    LINKS: a `[[slug]]` naming a page in another scope is unresolvable inside one
    root, so memgrep says `[BROKEN]` and the librarian used to report "target
    file missing" — a diagnosis whose repair (CREATE the page) is the opposite of
    the correct one (REMOVE the illegal downward link), and which fired on legal
    upward links too. Issue #115: an agent acting faithfully on that label
    duplicates existing pages across the boundary the scope rule exists to keep.

    So: ask per-scope, but answer with corpus-wide knowledge.

    * `slug_scope` — slug → the rank of the scope it resolves in (highest wins if
      a slug exists in two). Both slug forms memgrep resolves are indexed: the
      filename stem and the frontmatter `name:`.
    * `referenced_from` — slug → the ranks of the scopes that `[[link]]` to it.
      Used to spare a page from the ORPHAN finding when its only inbound link is
      a legal cross-scope one memgrep could not see from inside one root.
    """

    slug_scope: dict[str, int]
    referenced_from: dict[str, set[int]]


def _index_corpus(scopes: list[tuple[str, Path]]) -> CorpusIndex:
    """Build the corpus-wide `CorpusIndex` over every note in every scope root.

    Pure filesystem + regex — no memgrep call, so it costs one read of each note
    that the run is about to read anyway. Fence-aware for the same reason the
    shape scan is: a `[[link]]` inside a fenced doc EXAMPLE is not an edge, and
    memgrep's own parser already excludes fences from the link graph.
    """
    slug_scope: dict[str, int] = {}
    referenced_from: dict[str, set[int]] = {}
    for scope, memdir in scopes:
        rank = _SCOPE_RANK.get(scope.upper())
        if rank is None:
            continue  # an unknown scope label cannot be ordered — index nothing
        for path in memory_scopes.iter_note_files(memdir):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for slug in _note_slugs(path, text):
                # Highest scope wins: a slug present in both LOCAL and USER is
                # reachable from anywhere, so the upward (legal) reading is the
                # one that must not be reported as a violation.
                if slug_scope.get(slug, -1) < rank:
                    slug_scope[slug] = rank
            for slug in _referenced_slugs(text):
                referenced_from.setdefault(slug, set()).add(rank)
    return CorpusIndex(slug_scope=slug_scope, referenced_from=referenced_from)


def _note_slugs(path: Path, text: str) -> set[str]:
    """Every slug a `[[link]]` can resolve to this note by: stem + `name:` + its ATOM ids.

    The atom half (TRDD-JKJHV19B): `[[ATOM-XXXX-XXXX]]` is a legal, common link
    target — an atom is addressable, it just is not a FILE. `memgrep links
    --broken` answers "does a target file exist", so every atom link comes back
    `[BROKEN]`; without the ids here they then miss `slug_scope` too and
    `_classify_broken_link` falls to its unresolved branch, whose advice is to
    consider writing the missing page. Measured 2026-08-26: 4 live instances
    across the corpus, every one pointing at an atom that EXISTS, each advising a
    reader to create a page named `ATOM-9E4P-KYW5`. The instrument was answering
    a different question than the finding claimed — so widen what resolves rather
    than teach the reader to ignore the finding.

    Fence-aware for the same reason `_referenced_slugs` is: an atom marker inside
    a fenced doc EXAMPLE defines nothing, and letting one register a real slug
    would silently bless a link that resolves nowhere.
    """
    slugs = {path.stem}
    fm_lines, body_lines = _split_frontmatter(text)
    for ln in fm_lines:
        m = _FM_NAME_VALUE_RE.match(ln)
        if m:
            slugs.add(m.group("name"))
    in_fence = False
    for ln in body_lines:
        if _FENCE_RE.match(ln):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        # Both atom shapes are addressable and both occur in the live corpus: a
        # BODY atom declares its id as the `^anchor`, a LESSON declares it as
        # `id:` inside the footnote's address bracket.
        m = _ATOM_ANCHOR_RE.match(ln)
        if m:
            slugs.add(m.group("id"))
            continue
        m = _LESSON_ID_RE.match(ln)
        if m:
            slugs.add(m.group("id"))
    return slugs


def _referenced_slugs(text: str) -> set[str]:
    """Every `[[slug]]` this note references, ignoring fenced-code examples."""
    _, body_lines = _split_frontmatter(text)
    out: set[str] = set()
    in_fence = False
    for ln in body_lines:
        if _FENCE_RE.match(ln):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for m in _WIKILINK_RE.finditer(ln):
            out.add(m.group("slug").strip())
    return out


def _downward_reason(target_rank: int) -> str:
    """WHY a downward edge is forbidden — verbatim from memgrep's `downward_reason`.

    The two reasons call for the same repair but describe different damage, and
    only the TARGET layer decides which: anything pointing DOWN at LOCAL leaks
    machine-private data, and the remaining case (USER → PROJECT) is portability.
    """
    if target_rank == _SCOPE_RANK["LOCAL"]:
        return "PRIVACY: LOCAL pages are machine-private, and naming one from a shared scope publishes it"
    return "PORTABILITY: USER memory is global, but a project can be deleted, moved or renamed"


def _classify_broken_link(src: str, slug: str, rank: int, corpus: CorpusIndex) -> str | None:
    """One `[BROKEN]` edge → the finding that names its ACTUAL repair, or None.

    Three outcomes, because "memgrep could not resolve it inside this root" has
    three causes with three different fixes (issue #115):

    * resolves in a LOWER scope → an illegal DOWNWARD link. Repair: REMOVE it.
    * resolves in a HIGHER scope → a legal UPWARD reference. Not a finding at
      all; memgrep's lint blesses these explicitly ("unreciprocatable by design").
      Reporting it was the librarian calling correct behaviour a defect.
    * resolves nowhere → unresolved. ADVISORY, not "broken": the protocol says a
      `[[name]]` with no target yet "is fine; it marks something worth writing
      later, not an error". It may still be a rename casualty, so it is surfaced
      — but worded so the reader is not told a file is missing that isn't.
    """
    target = corpus.slug_scope.get(slug)
    if target is None:
        return (
            f"{src}: unresolved [[{slug}]] link — a forward reference (fine — it "
            f"marks a page worth writing) or a rename casualty (advisory)"
        )
    if target > rank:
        return None  # legal upward cross-scope reference
    if target < rank:
        name = next(s for s, r in _SCOPE_RANK.items() if r == target)
        return (
            f"{src}: downward cross-scope [[{slug}]] link — the target is a {name} "
            f"page; REMOVE the link (do not create the page) — {_downward_reason(target)}"
        )
    return (
        f"{src}: broken [[{slug}]] link — a same-scope page claims this slug but "
        f"memgrep cannot resolve it (advisory)"
    )


def _parse_broken_links(stdout: str, memdir: Path, scope: str, corpus: CorpusIndex) -> list[str]:
    """Parse `memgrep links --broken` → findings that name each edge's real repair.

    Each line is `<from>:LINE -> <slug>  [BROKEN]` (verified live — the target
    token is the literal `[BROKEN]` marker, NOT a path, so the plain-`links`
    `_LINK_RE` cannot be reused). Every slug is then resolved against the WHOLE
    corpus by `_classify_broken_link`, because `[BROKEN]` inside one root means
    only "not in THIS root". Deduped per (from, slug); non-note sources
    (MEMORY.md etc.) are skipped.
    """
    rank = _SCOPE_RANK.get(scope.upper())
    out: set[str] = set()
    for raw in stdout.splitlines():
        m = _BROKEN_LINK_RE.match(raw)
        if not m:
            continue
        src = _rel_token(m.group("from"), memdir)  # F20: rel path, not basename
        if not _owned_note(src, memdir):
            continue
        if rank is None:
            # Unknown scope label ⇒ no direction to reason about. Report the raw
            # fact without a diagnosis rather than guessing one.
            out.add(f"{src}: unresolved [[{m.group('slug')}]] link (advisory)")
            continue
        finding = _classify_broken_link(src, m.group("slug"), rank, corpus)
        if finding:
            out.add(finding)
    return sorted(out)[:_MAX_LINK_FINDINGS]


def _parse_orphans(stdout: str, memdir: Path, scope: str, corpus: CorpusIndex) -> list[str]:
    """Parse `memgrep links --orphans` → sorted findings of notes with no inbound links.

    Each line is a bare `.md` path. An orphan page is one nothing else links to —
    a candidate for a `[[link]]` from its topic's canonical page (the wiki
    invariant: tangential mentions link, they don't float). Non-note files are
    skipped. We surface the orphan as advisory (a brand-new note is briefly an
    orphan; this is a hint, not an error).

    NOTE: this is only called when the corpus HAS a link graph (see
    `_collect_link_findings`) — in a corpus where no note links any other, EVERY
    note is trivially an orphan, which is noise, not signal (and would flag the
    whole standalone-note LOCAL corpus). Orphans are meaningful only relative to
    an existing link structure a page was left out of.
    """
    rank = _SCOPE_RANK.get(scope.upper())
    out: set[str] = set()
    for raw in stdout.splitlines():
        m = _ORPHAN_RE.match(raw)
        if not m:
            continue
        name = _rel_token(m.group("path"), memdir)  # F20: rel path, not basename
        if not _owned_note(name, memdir):
            continue
        # "Orphan" from memgrep means "no inbound edge INSIDE THIS ROOT" — but a
        # page linked from a LOWER scope (a legal upward reference) is not
        # orphaned, it is cited across a boundary memgrep could not see (issue
        # #115 FP 2). Only a lower-ranked referrer spares it: a reference from a
        # HIGHER scope is the illegal downward link, already reported as such,
        # and letting it suppress the orphan finding would hide two defects at
        # once. Slugs come from the same corpus index the link classifier uses.
        if rank is not None:
            path = memdir / name
            try:
                slugs = _note_slugs(path, path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                slugs = {path.stem}
            if any(r < rank for s in slugs for r in corpus.referenced_from.get(s, ())):
                continue
        out.add(f"{name}: orphan page (no inbound [[links]]) (advisory)")
    return sorted(out)[:_MAX_LINK_FINDINGS]


def _collect_memory_sync_findings(_memdir: Path) -> list[str]:
    """RETIRED (issue #55) — the MEMORY.md↔disk sync check no longer fires.

    MEMORY.md used to be the authoritative human index, so a note on disk that
    it did not list (or an index line pointing at a deleted note) was a real
    drift. That ended when recall moved 100% into memgrep's SQLite index.
    MEMORY.md is the HARNESS's file and the two memory systems COEXIST: it lists
    what the harness wrote, not the wiki corpus, and the janitor maintains exactly
    ONE line in it — the bridge link to `<project>-overview.md` (see
    `markdown-memory-recall.md`). Diffing it against the wiki corpus therefore
    flagged EVERY note as "missing from MEMORY.md" — comparing two different
    systems' contents, pure false-positive noise. Retired to a no-op, not deleted, so
    its callers (`_collect_link_findings`, the rank-4 renderer) stay wired and a
    future index mechanism can re-home here if one is ever reintroduced.

    `_memdir` is accepted (unchanged call sites) but unused.
    """
    return []


def _collect_link_findings(
    binary: str, memdir: Path, linked: set[frozenset[str]], scope: str, corpus: CorpusIndex
) -> tuple[list[str], list[str], list[str]]:
    """Run the rank-4 link-graph + MEMORY.md-sync checks for ONE scope root.

    Returns `(broken, orphans, index_sync)`. `broken` comes from `memgrep links
    --broken` (always actionable — a dangling `[[link]]`, zero false positives);
    `index_sync` is a pure-Python MEMORY.md↔disk diff (no memgrep). `orphans`
    (from `memgrep links --orphans`) is surfaced ONLY when `linked` is non-empty
    — i.e. the corpus has a real link graph a page could be left out of. In a
    corpus with NO links, every note is trivially an orphan (pure noise that
    would flag the whole standalone-note LOCAL corpus), so orphans stay silent.
    Each sub-check degrades to an empty list on a memgrep failure (graceful — the
    detector never crashes the heartbeat just because one query failed).
    """
    broken_out = _run_memgrep(binary, ["links", "--broken"], memdir)
    broken = _parse_broken_links(broken_out, memdir, scope, corpus) if broken_out else []

    orphans: list[str] = []
    if linked:
        orphans_out = _run_memgrep(binary, ["links", "--orphans"], memdir)
        orphans = _parse_orphans(orphans_out, memdir, scope, corpus) if orphans_out else []

    index_sync = _collect_memory_sync_findings(memdir)
    return broken, orphans, index_sync


def _reindex_scope(binary: str, memdir: Path) -> None:
    """Refresh memgrep's persistent SQLite index for ONE scope root (rank 8).

    `memgrep reindex <root>` builds/updates the `.memgrep/index.db` sidecar; it
    is git-incremental (only changed files re-parse) so it is cheap on the 6h
    cadence. Failure-tolerant: `_run_memgrep` already logs a non-zero exit and
    returns None, and a reindex failure is non-fatal (the live walk still returns
    correct results — only the index speed-up is lost), so we simply discard the
    result and continue. The index sidecar is self-gitignored by memgrep, so this
    never dirties the (PROJECT-scope) repo tree.
    """
    _run_memgrep(binary, ["reindex"], memdir)


def _analyze_scope(binary: str, memdir: Path, scope: str, corpus: CorpusIndex) -> ScopeReport:
    """Run the per-scope candidate + integrity analysis on ONE memory root.

    Returns a `ScopeReport` for this root alone — NEVER mixing notes across
    scopes (the per-scope invariant of TRDD-c77dae09: a LOCAL note and a PROJECT
    note are different layers and must not be clustered together). A scope with no
    notes yields an empty report so the caller omits it from the proposal.

    Aggregation/conflict candidates need ≥2 notes; the page-SHAPE pass (rank 3)
    runs on EVERY note independently — a single malformed note must surface even
    when the scope has only one note (so the early `<2 notes` / `no clusters`
    returns no longer short-circuit the shape pass).
    """
    report = ScopeReport(scope="")  # scope label is set by the caller
    # F20 (wikimem audit 2026-07-07): the has-note gate must RECURSE (SSOT scan)
    # — a scope whose notes all live under `wikimem/` (exactly what the coexistence
    # harvest produces) was skipped entirely by the old top-level iterdir.
    if not memory_scopes.iter_note_files(memdir):
        return report

    # Refresh the persistent SQLite index FIRST (rank 8) so the corpus index
    # stays fresh on the 6h cadence. `reindex` is cheap — it is git-incremental,
    # re-parsing only files changed since the last indexed commit (memgrep is
    # already git-aware), so the constant background churn costs near-nothing.
    # Failure is tolerated: on a reindex error the live walk still produces
    # correct results (it just silently loses the index speed-up), so we log and
    # continue rather than skipping the scope.
    _reindex_scope(binary, memdir)

    # Page-shape integrity runs per-note, independent of clustering (rank 3).
    report.shape = _collect_shape_findings(memdir)

    # The resolved cross-file link graph (one memgrep call) — reused by BOTH the
    # rank-4 orphan gate (orphans are only meaningful when a link graph exists)
    # and the conflict-candidate exclusion (a cross-linked pair is not a
    # conflict). Computed once here so we don't run `links` twice.
    links_out = _run_memgrep(binary, ["links"], memdir)
    linked = _parse_links(links_out, memdir) if links_out else set()

    # Link-graph integrity + MEMORY.md sync run per-root, independent of
    # clustering (rank 4) — a broken link or a stale index line must surface even
    # when no two notes share a topic.
    report.broken, report.orphans, report.index_sync = _collect_link_findings(
        binary, memdir, linked, scope, corpus
    )

    # The LINK LAW audit (rank 4, TRDD-bc16d602): every note→note link must have
    # its reciprocal. Reuses the SAME `links` stdout — no extra memgrep call.
    if links_out:
        report.one_sided = _collect_one_sided_findings(_parse_links_directed(links_out, memdir))

    index_out = _run_memgrep(binary, ["index", "--markdown"], memdir)
    notes = _parse_index(index_out, memdir) if index_out else {}

    if len(notes) >= 2:
        clusters = _build_clusters(notes)
        if clusters:
            report.clusters = clusters
            # Conflict detection needs each note's FULL text (body included) to
            # spot a contradiction signal (a number/antonym clash) — the index
            # only carries name+description. Read the cluster's notes once.
            note_texts = _read_note_texts(memdir, notes.keys())
            report.conflicts, report.split_suppressed = _conflict_pairs(
                notes, linked, note_texts
            )
            if report.split_suppressed:
                # Logged UNCONDITIONALLY, before any has_findings() gate can drop this scope.
                # When suppression is working perfectly the report is never written at all, so
                # the log is the only place the trace can survive — and a silencing rule whose
                # effect leaves no record anywhere is indistinguishable from a broken scan.
                state.log_line(
                    "memory-librarian",
                    f"{scope}: {len(report.split_suppressed)} conflict pair(s) suppressed as "
                    "same-split siblings: "
                    + "; ".join(f"{a} vs {b}" for a, b, _ in report.split_suppressed),
                )

    return report


def _render_scope_section(report: ScopeReport) -> list[str]:
    """Render ONE scope's candidates + integrity findings as markdown lines.

    Each scope gets its own section so a reader (and the agent applying the
    reorg) never confuses a LOCAL candidate with a PROJECT/USER one — the
    per-scope separation is visible in the proposal, not just in the analysis.
    Sections: Aggregation candidates, Conflict candidates, Page shape (rank 3),
    Broken links / Orphan pages / MEMORY.md sync (rank 4).
    """
    lines: list[str] = [
        f"## {report.scope} scope",
        "",
        "### Aggregation candidates",
        "",
    ]
    if report.clusters:
        for tag in sorted(report.clusters)[:_MAX_CLUSTERS_LISTED]:
            members = report.clusters[tag]
            lines.append(f"- topic `{tag}` ({len(members)} notes): {', '.join(members)}")
    else:
        lines.append("- (none)")
    lines += ["", "### Conflict candidates", ""]
    if report.conflicts:
        for a, b, tag in report.conflicts[:_MAX_PAIRS_LISTED]:
            lines.append(f"- topic `{tag}`: {a} vs {b}")
    else:
        lines.append("- (none)")
    if report.split_suppressed:
        # Rendered as a NOTE, not as a candidate row: nothing here is work for the agent. It is
        # here so a reader can audit what the split-lineage rule silenced, and challenge it — a
        # pair listed below that is NOT actually a split sibling is the bug report this section
        # exists to make possible.
        lines += ["", "> Not offered (same-split siblings — the janitor's own split produced both):"]
        for a, b, tag in report.split_suppressed[:_MAX_PAIRS_LISTED]:
            lines.append(f"> - topic `{tag}`: {a} vs {b}")

    # Page shape — structural integrity per note (rank 3). Listed only when there
    # is something to fix; a clean corpus shows "(none)" so the section's meaning
    # is unambiguous (checked, nothing wrong) vs absent (not checked).
    lines += ["", "### Page shape", ""]
    if report.shape:
        for issue in report.shape[:_MAX_SHAPE_FINDINGS]:
            lines.append(f"- {issue}")
    else:
        lines.append("- (none)")

    lines += _render_link_section(report)
    lines.append("")
    return lines


def _sync_corpus_tickets(per_scope: list[ScopeReport]) -> None:
    """One record-only MEMCORP ticket per scope that has findings; close it when none are left.

    WHY (janitor#424, PRRD G34.1): the advisory line of this detector files no repair ticket, so this is the
    record that keeps the findings tracked. The kind is `memory-corpus`, which no agent is dispatched for."""
    if CORPUS_TICKET_CODE not in issue_catalog.ISSUE_CATALOG:
        return
    live: set[str] = set()
    for r in per_scope:
        counts = (
            ("broken link", r.broken), ("orphan page", r.orphans), ("index mismatch", r.index_sync),
            ("one-sided link", r.one_sided), ("page-shape", r.shape),
            ("possible duplicate group", r.clusters), ("possible conflict", r.conflicts),
        )
        detail = ", ".join(f"{len(found)} {label}" for label, found in counts if found)
        if not detail:
            continue
        key = f"{CORPUS_TICKET_CODE}:{r.scope}"
        live.add(tickets.normalize_dedupe_key(key))
        raised = issue_catalog.raise_issue(
            CORPUS_TICKET_CODE,
            where=r.scope,
            dedupe_key=key,
            origin="memory-librarian",
            scope=r.scope,
            detail=detail,
            found=f"{detail}; see {PROPOSAL_NAME} in the LOCAL memory root",
        )
        if not raised.ok:
            state.log_line("memory-librarian", f"corpus ticket for {r.scope} not filed: {raised.why}")
    if _memgrep_failures:
        return  # a missing finding may be a failed call, not a repaired page
    for t in tickets.load_all():
        if (
            t.kind == "memory-corpus"
            and t.origin == "memory-librarian"
            and t.dedupe_key.startswith(f"{CORPUS_TICKET_CODE}:")
            and t.status == tickets.OPEN
            and t.dedupe_key not in live
        ):
            tickets.save(tickets.mark_invalid(t, now=int(time.time()), why="finding no longer reproduces in a librarian pass"))


def _render_link_section(report: ScopeReport) -> list[str]:
    """Render the rank-4 link/orphan/MEMORY.md-sync findings for one scope.

    Kept as its own helper so piece 2 owns this block; on the piece-1 commit the
    three lists are always empty (populated by `_analyze_scope` only once rank 4
    lands), so every subsection renders `- (none)`.
    """
    lines: list[str] = ["", "### Broken links", ""]
    if report.broken:
        for issue in report.broken[:_MAX_SHAPE_FINDINGS]:
            lines.append(f"- {issue}")
    else:
        lines.append("- (none)")
    lines += ["", "### Orphan pages", ""]
    if report.orphans:
        for issue in report.orphans[:_MAX_SHAPE_FINDINGS]:
            lines.append(f"- {issue}")
    else:
        lines.append("- (none)")
    lines += ["", "### MEMORY.md sync", ""]
    if report.index_sync:
        for issue in report.index_sync[:_MAX_SHAPE_FINDINGS]:
            lines.append(f"- {issue}")
    else:
        lines.append("- (none)")
    lines += ["", "### One-sided links (the link law)", ""]
    if report.one_sided:
        for issue in report.one_sided[:_MAX_LINK_FINDINGS]:
            lines.append(f"- {issue}")
    else:
        lines.append("- (none)")
    return lines


def _render_proposal(per_scope: list[ScopeReport]) -> str:
    """Render the human/agent-facing proposal markdown across ALL scopes.

    The proposal is git-trackable BY THE USER, but the detector only WRITES it —
    it never touches a note. It is advisory input for an agent's conscious
    merge/correction pass (the actual reorg is the agent's job, not this
    detector's). Candidates are grouped PER SCOPE (LOCAL/PROJECT/USER) — the
    librarian never proposes a cross-scope merge (TRDD-c77dae09).
    """
    lines: list[str] = [
        "# Memory reorganization — PROPOSED (surfaced by janitor memory-librarian)",
        "",
        "_Auto-generated by the ai-maestro-janitor `memory-librarian` detector",
        "(TRDD-c77dae09). These are CANDIDATES surfaced for an AGENT to review —",
        "the janitor never moves, merges, edits, or deletes a memory note. An",
        "agent makes the conscious consolidation/correction decision; do not treat",
        "this file as having mutated anything. Candidates are grouped PER SCOPE —",
        "the librarian never proposes merging a note across scopes (a LOCAL note",
        "and a PROJECT/USER note are different layers)._",
        "",
    ]
    for report in per_scope:
        lines += _render_scope_section(report)
    return "\n".join(lines)


def _candidate_fingerprint(per_scope: list[ScopeReport]) -> str:
    """A stable hash of the per-scope finding SET so dedupe is silent on an
    unchanged corpus.

    Sorted so directory/parse order never changes the key. A new cluster, a new
    conflict pair, a new page-shape issue, a new broken-link/orphan, or a new
    MEMORY.md-sync mismatch in ANY scope changes the fingerprint → a fresh
    heartbeat finding. The scope label is part of the key so the same finding
    appearing in a different scope is a distinct candidate.
    """
    parts: list[str] = []
    for r in per_scope:
        cluster_sig = ";".join(
            f"{tag}:{'|'.join(r.clusters[tag])}" for tag in sorted(r.clusters)
        )
        conflict_sig = ";".join(
            sorted("|".join(sorted((a, b))) + f"@{tag}" for a, b, tag in r.conflicts)
        )
        shape_sig = "|".join(sorted(r.shape))
        broken_sig = "|".join(sorted(r.broken))
        orphan_sig = "|".join(sorted(r.orphans))
        sync_sig = "|".join(sorted(r.index_sync))
        one_sided_sig = "|".join(sorted(r.one_sided))
        parts.append(
            f"{r.scope}=={cluster_sig}##{conflict_sig}"
            f"##S:{shape_sig}##B:{broken_sig}##O:{orphan_sig}##M:{sync_sig}"
            f"##L:{one_sided_sig}"
        )
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:12]


def main() -> int:
    # F3 (wikimem audit runtime): line 33 promises graceful no-op / never crashes
    # the heartbeat, but nothing enforced it — same contract gap as
    # memory-maintenance. The catch-all IS the contract: log, no stdout, exit 0.
    try:
        return _run()
    except Exception as exc:  # noqa: BLE001 — deliberate fail-open catch-all
        try:
            detail = f"unexpected error (fail-open no-op): {exc}"
        except Exception:  # noqa: BLE001 -- str(exc) can raise any type; fall back to the type name
            detail = f"unexpected error (fail-open no-op): {type(exc).__name__}"
        try:
            state.log_line("memory-librarian", detail)
        except (OSError, RuntimeError, ValueError):
            # why: the failed diagnostic write is not retried. The tuple names every type log_line can raise:
            # RuntimeError (Path.expanduser in log_dir), OSError, and UnicodeEncodeError (a ValueError).
            pass
        return 0


def _run() -> int:
    state.init_state()

    # The three-scope roots that exist (LOCAL → PROJECT → USER, most-specific
    # first). LOCAL is the always-present primary root where the proposal lands.
    scopes = _resolve_scope_dirs()
    # Graceful no-op: no memory dir in ANY scope → nothing to organize.
    if not scopes:
        return 0
    local_memdir = scopes[0][1]  # LOCAL is always first (or the only scope)
    _redirect_orphaned_proposals(scopes, local_memdir)

    binary = _find_memgrep()
    if binary is None:
        # memgrep absent → silent no-op (degrade, never break). Logged, not printed.
        state.log_line("memory-librarian", "memgrep not resolved — skipping")
        return 0

    # Analyze EACH scope SEPARATELY — never cluster/conflict across scopes
    # (TRDD-c77dae09). A scope with no findings is dropped from the proposal.
    per_scope: list[ScopeReport] = []
    total_agg = 0
    total_conf = 0
    total_shape = 0
    total_link = 0  # broken-links + orphans + MEMORY.md-sync + one-sided (rank 4)
    # Corpus-wide slug/reference index, built ONCE over every root. The link
    # checks need it because a `[[slug]]` naming another scope is unresolvable
    # inside one root, and the per-scope answer was being reported as a
    # corpus-wide claim (issue #115).
    corpus = _index_corpus(scopes)
    _memgrep_failures.clear()
    for scope, memdir in scopes:
        report = _analyze_scope(binary, memdir, scope, corpus)
        report.scope = scope
        if report.has_findings():
            per_scope.append(report)
            total_agg += len(report.clusters)
            total_conf += len(report.conflicts)
            total_shape += len(report.shape)
            total_link += (
                len(report.broken) + len(report.orphans)
                + len(report.index_sync) + len(report.one_sided)
            )

    # Before both early returns: an unchanged finding set must keep its ticket, and an empty one must close it.
    try:
        _sync_corpus_tickets(per_scope)
    except Exception as exc:  # noqa: BLE001 -- the ticket store must never cost the reader the proposal below
        state.log_line("memory-librarian", f"corpus ticket sync failed: {exc}")

    if not per_scope:
        # Nothing to surface in any scope → silent no-op.
        state.rotate_log_if_big("memory-librarian")
        return 0

    # Dedupe BEFORE writing the proposal: an unchanged finding set must be a
    # complete no-op (no heartbeat line AND no proposal churn), so the detector
    # is idempotent on a stable corpus. The seen-file keys on the finding
    # fingerprint; emit_once returns the line only on a NEW set.
    seen = state.state_dir() / "memory-librarian-seen.txt"
    fingerprint = _candidate_fingerprint(per_scope)
    n_scopes = len(per_scope)
    scope_note = "" if n_scopes == 1 else f" across {n_scopes} scopes"
    # The heartbeat line counts every surfaced finding class; the zero-count
    # classes are omitted so the line stays short on a corpus with only one issue
    # type. Aggregation + conflict are always shown (the original two duties).
    extra = ""
    if total_shape:
        extra += f" + {total_shape} page-shape"
    if total_link:
        extra += f" + {total_link} link/sync"
    msg = (
        f"[memory-librarian] {total_agg} aggregation + {total_conf} conflict"
        f"{extra} finding(s){scope_note} — see {PROPOSAL_NAME}"
    )
    line = dedupe.emit_once(seen, f"reorg-{fingerprint}", msg)
    if line is None:
        # Unchanged candidate set — stay completely silent and do not rewrite the
        # proposal (idempotent: re-running on a rational corpus produces no churn).
        state.rotate_log_if_big("memory-librarian")
        return 0

    # NEW candidate set: write/refresh the proposal into the LOCAL root (atomic;
    # it is NOT a note — zero memory-note mutation) and emit the one-line finding.
    proposal = _render_proposal(per_scope)
    try:
        state.atomic_write(local_memdir / PROPOSAL_NAME, proposal)
    except OSError as exc:
        # If we cannot write the proposal, do NOT emit a line that points at a
        # file that isn't there — log and stay silent.
        state.log_line("memory-librarian", f"could not write proposal: {exc}")
        return 0

    print(line)
    state.rotate_log_if_big("memory-librarian")
    return 0


if __name__ == "__main__":
    sys.exit(main())
