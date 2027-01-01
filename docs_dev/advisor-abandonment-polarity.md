# Advisor: the abandonment polarity in the runaway-guard kill path

Role: ADVISOR. Repo: `ai-maestro-janitor` (`<repo>`).
Date: 2026-10-20. All measurements below were taken on the owner's live host during this
session, with the shipped code loaded from the working tree (which is ahead of `HEAD`).

---

## 0. Verdict up front

**Do not implement the candidate fix as written.** Positive-root-ownership is the right
*polarity* but the wrong *mechanism*: it identifies ownership by walking to the root of the
process tree, and on macOS the root of every long-lived process is `launchd` (pid 1) — so the
rule degenerates to "the root is launchd, which is not a Claude root, so refuse" and the guard
is inert for the same reason it is inert today, only with more code.

The mechanism that works is already present in the process environment and has been measured on
this host: **`CLAUDE_PID`**. It is a positive, unforgeable-ish pointer from a descendant to the
`claude` process that owns it, and it *survives reparenting* (the case the ancestry channel
cannot see at all). Abandonment then becomes a liveness test on that pointer's target, not an
inference from the shape of a tree.

Before the rest: **the "0 of 37" measurement in the request is not caused by A-1, and
re-attributing the inertness to A-1 would send the fix in the wrong direction.** See §6.

---

## 1. The measurements that settle the design

All taken on the owner's host, 2026-10-20, with `scripts/lib/runaway_guard.py` loaded from the
working tree.

### 1.1 `CLAUDE_PID` exists, points at the owning `claude` process, and outlives it

Across the whole host, 48 processes carry `CLAUDE_PID`. There are 7 distinct values, and **6 of
the 7 point at a live process whose `comm` is exactly `claude`**; the 7th (20716) points at a
process that is **already dead**, and its 4 children are still running:

```
CLAUDE_PID=91163 alive=True  cmd='claude --continue ...'  children=4
CLAUDE_PID=20716 alive=False cmd=''                        children=4
CLAUDE_PID=84126 alive=True  cmd='claude --continue ...'  children=13
CLAUDE_PID=33461 alive=True  cmd='claude --continue ...'  children=3
CLAUDE_PID=65246 alive=True  cmd='claude --continue ...'  children=4
CLAUDE_PID=27435 alive=True  cmd='claude --continue ...'  children=6
```

The four orphans of the dead owner 20716 are real, running, and 39 000 s old:

```
pid=13033 dead_owner=20716  node .../ai-maestro/node_modules/.bin/tsx server.mjs
pid=13145 dead_owner=20716  node .../node at 22/.../node --require .../ai-maestro/...
pid=13160 dead_owner=20716  .../esbuild --service
pid=13167 dead_owner=20716  .../esbuild --service
```

This is exactly the class the feature was built for: a Claude Code session died, its children
were reparented, and they keep burning memory. The current rules cannot see them: pid 13033's
chain dead-ends at a reparented `tsx` (no `claude` basename anywhere), so A-1 calls it
"abandoned", but the shape allowlist does not contain `tsx server.mjs`, so it is never
selected. Meanwhile `alcore serve` (1 545 MB, ppid=1, 1 724 s) — the exact `ppid=1` reparented
case the module docstring names as the justification for the env channel — carries
`CLAUDE_PID=27435`, and 27435 is a **live** `claude`.

### 1.2 `CLAUDE_PID` beats the ancestry channel on the reparenting case

`CLAUDE_PID` is present on processes that have **no `claude` ancestor at all** (the reparented
case) — that is exactly the case `claude_ancestor` is blind to, and the case the module
docstring says the env channel exists to catch. So the env channel is not merely "an
inheritance test"; it carries a *pointer* that the ancestry channel cannot reconstruct.

### 1.3 The ancestry table is stale/partial in a way that matters

`snapshot_ancestry` is a second `ps` call, and the two snapshots disagree: on one run,
`rows` was 1 006 and `anc` 975; on another, `rows` 862 and `anc` 975; on a third, 1 087 total
processes vs 975 in the ancestry table. The ancestry table is *missing* live pids that the row
list contains. `is_abandoned` already handles this correctly (`row.pid not in ancestry → not
abandoned`), which is good, and any new rule must keep that property: **a pid absent from the
table is UNKNOWN, never "abandoned"**.

### 1.4 The forbidden-client list has no structural alternative available

The owner's directive names a *class* ("codex or copilot, etc."). Measured on this host:

- `codex` runs as `/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex app-server` and as `codex-app-server-supervisor.sh`. Its env carries `CODEX_LISTEN_URL` and `XPC_SERVICE_NAME` — vendor-specific, and `XPC_SERVICE_NAME` is not a reliable discriminator (macOS sets it for many XPC services).
- `late` (an AI client, confirmed running: pids 28604, 97520) carries **no** distinguishing env marker at all.
- `aider` sets `AIDER_EDITOR` — but that is an editor variable, and it is set by the *user's* shell, not only by aider.

There is no vendor-neutral signal that says "this process belongs to a non-Claude AI client".
The Claude family has markers (`CLAUDECODE`, `CLAUDE_*`); other clients do not, by construction.

### 1.5 Claude Desktop is positively identifiable, and it is NOT running

`/Applications/Claude.app` is installed, bundle id `com.anthropic.claudefordesktop`, helpers
`com.anthropic.claudefordesktop.helper` (all four helper apps share the id). The app is
**not currently running** — no `Claude`/`Claude Helper` process exists on the host right now.
So the "Desktop descendants read as abandoned" hazard is real in the code but unmeasurable on
this host today.

---

## 2. Q1 — Is positive-root-ownership the right shape?

**The polarity is right; the mechanism is wrong, and it is wrong in a way that makes the guard
inert.**

### 2.1 Why root-walking cannot work on macOS

Every long-lived process on macOS has `launchd` (pid 1) at the root of its tree. A process
whose Claude session died is *reparented to pid 1* — that is precisely what makes it an
orphan. So "walk to the root, is the root a Claude-family root?" answers **"no"** for exactly
the processes the feature exists to kill, and "yes" only for processes still inside a live
session (which must not be killed). The rule inverts: it would select live work and refuse
orphans. The candidate fix is not merely conservative, it is **anti-correlated with its
purpose**.

The candidate's escape hatch — "a chain whose root is UNRECOGNISED is UNKNOWN and must REFUSE"
— makes this explicit: on macOS the root is essentially always `launchd`, i.e. UNRECOGNISED,
i.e. refuse. The candidate is a rule that refuses everything.

### 2.2 What the shape should be

The question the guard must answer is not *"who owns this process?"* — the env channel already
answers that, adequately, and the owner's directive is a permission question, not an ownership
question. The question is:

> **Is the Claude Code session that started this process still alive?**

That is a **liveness question about a positively-identified owner**, and the host already
carries the identifier: `CLAUDE_PID`.

So the correct shape is:

```
ATTRIBUTION  (who)  : the process carries a Claude marker  -> it descends from Claude Code
                        (or it has a `claude` ancestor)
OWNERSHIP    (whose) : CLAUDE_PID names the owning process, or the nearest `claude`-family
                        ancestor does
ABANDONMENT  (alive?): the named owner is NOT alive
```

`CLAUDE_PID` is the missing third term. Today the code has ATTRIBUTION and then guesses
ABANDONMENT from the tree shape, which is why A-1 and the ancestry channel collapsed into each
other.

Note the polarity inversion this produces, and it is the one the directive asks for:
**kill only if PROVEN Claude-owned AND PROVEN owner-dead.** Today the code says
"kill unless PROVEN live-session-owned". The candidate fix flips the polarity but keeps a
mechanism that cannot prove ownership.

### 2.3 The three specific sub-cases you asked about

**(a) Claude Code process reparented to launchd after its session died.**
This is the case the feature was built for, and it is the case the ancestry channel cannot
see. `CLAUDE_PID` handles it perfectly: the pointer is in the *environment*, which survives
reparenting, and its target is gone from the process table. Measured: the four orphans of dead
owner 20716. Under the candidate fix these are refused (root = launchd = UNRECOGNISED); under
the `CLAUDE_PID` fix they are selected. This single case is the difference between a working
daemon and an inert one.

**(b) A process whose session died but whose zombie/orphan intermediate is still in the table.**
Under `CLAUDE_PID`, the answer does not depend on the intermediate at all: the owner's pid is
gone, therefore abandoned. This is strictly better than tree-walking, which has to make a
judgement about whether a lingering intermediate counts as "the session". A zombie is
definitionally not a live session.

**(c) The ancestry table is a separate, possibly stale `ps` call.**
This is the strongest argument against any tree-walking rule, including the candidate. A rule
whose correctness depends on the completeness of a second `ps` snapshot inherits that
snapshot's staleness: a pid that exited between the two calls makes the chain "dead-end" and
the process reads as "abandoned"; a pid that was *born* between the two calls is missing and
the chain "dead-ends" earlier than it should. The current `is_abandoned` handles this by
refusing to treat a missing pid as abandoned, which is right — but a root-walking rule needs
the *whole* chain to be present and is inherently more exposed.

`CLAUDE_PID` liveness is checked with `os.kill(pid, 0)`-style existence against the *live* OS
process table, not against a snapshot, so it is not exposed to snapshot skew. The owner pid
being dead is checked at kill time, not snapshot time.

**One caveat, stated honestly:** `CLAUDE_PID` is not currently in `CLAUDE_ENV_MARKERS`, so it is
not yet part of the attribution test. It must be added, and it must be read as a *value*, not
as a boolean marker — the code needs the pid, not just the fact of its presence. That means the
env probe has to change shape (from `has_claude_env(pid) -> bool` to something that returns the
parsed owner pid), and that is the main implementation cost of my recommendation.

---

## 3. Q2 — Telling Claude Desktop from another AI client

**A name set is the only option, and it should be a *bundle-path* set, not an executable-name
set.** But the important structural point is different: **the guard should not have to tell
them apart by name at all**, if the owner-pid rule is used, because the question "is this a
Claude Desktop process?" only ever arises for a process the guard is *about to kill* — and the
guard should not kill a Desktop process for a reason unrelated to the Desktop question.

Concretely, three recommendations:

**(a) Identify the Claude family positively, by bundle identity, not by a bare name.**
`com.anthropic.claudefordesktop` is the bundle identifier and it is stable across
`Claude.app` and all four helper apps. The executable basename `Claude` (capital C) is a
*convention* of the bundle, and macOS renames helper executables freely
(`Claude Helper (Renderer)`), so a basename set is fragile where a bundle id is not.

**(b) Prefer the "same family, different product" rule over the "forbidden client" list.**
The directive says: kill what Claude Code caused, *including* Claude Desktop if possible; do
not touch codex/copilot/etc. The natural structural formulation is:

- **Claude family** (Claude Code CLI, Claude Desktop) → *in scope*, subject to the ownership
  and liveness tests.
- **Other AI clients** → *out of scope*, and the only reliable discriminator is the client's
  own name, because there is no vendor-neutral marker (§1.4).

So the name list stays, but it is the *other* direction that needs the list, not the Claude
direction. The Claude direction should be identified by a positive family test.

**(c) The `late` case proves the list must be a lower bound and must not be the only defence.**
`late` was added on day one because it was measured running. Under the current A-1 rule, a
`late` process has no `claude` ancestor, so it measures as "abandoned" — the list is the *only*
thing stopping it. Under a positive-ownership rule that requires a *proven Claude owner* (a
`CLAUDE_PID`, or a `claude`-family ancestor, or the env markers), a `late` process that was
never started from a Claude session has no owner proof and is refused **by the ownership rule**,
not by the name list. The name list becomes a *second* line of defence rather than the only one.
That is the structural improvement the candidate fix was groping for, and it does not require a
name list to be exhaustive.

**Important:** the ownership test must be a proof of a *Claude* owner, not merely the presence
of *some* owner. A `CLAUDE_PID` is a Claude Code session id reference by construction.

---

## 4. Q3 — Name list or structural rule?

**Both, at different levels, and the split is forced by the physics of the problem.**

- **Structural rule for the Claude family (in scope).** Positive identification: `claude`
  executable basename (case-insensitively, so `Claude` Desktop is included), a
  `com.anthropic.claudefordesktop*` bundle path, a Claude env marker, or a `CLAUDE_PID`.
- **Name list for the *other* clients (out of scope).** Unavoidable. §1.4 measured it: `late`
  has no distinguishing env var; `codex`'s only markers are vendor-specific and
  `XPC_SERVICE_NAME` is not a discriminator; there is no "is an AI client" property to test.
  Any structural substitute would be "does it look like a coding agent", which is a heuristic
  with false positives (a `node` process running a plugin) and false negatives.

**Is this an OWNER DECISION? Partly, and the split is:**

- The **proposition** "the janitor kills only processes it can prove descend from a Claude
  Code (or Claude Desktop) session whose session is no longer running" is **not** an owner
  decision. It is a direct restatement of the directive the owner already gave, and it should
  be implemented as such. Failing to prove ownership must mean *refuse*.
- The **membership of the forbidden-client name list** *is* an owner decision in the sense that
  it is a policy list about third-party software. But the design should make the list
  non-load-bearing, so that forgetting an entry is a *performance* bug (one more thing the
  guard may refuse) and never a *safety* bug (killing a foreign client's work). **That is the
  defensible default**, and it does not need the owner: the list becomes advisory, and
  ownership-proof becomes the gate.
- The **one thing genuinely worth asking the owner** is whether Claude Desktop's descendants
  should be in scope at all, given the directive's hedge ("if it is possible to handle those
  sessions too"). That is a product decision, not a technical one, and it cannot be settled by
  measurement. My recommendation: **ask, but do not block on it** — implement the family
  identification to cover Desktop, and let Desktop's *kill eligibility* fall out of the same
  ownership+liveness test. Desktop is not currently running, so this is a design-time
  decision with no live consequence either way.

---

## 5. Q4 — Preserving usefulness while failing toward the safe side

This is the part where I think the candidate fix is most wrong, and where the owner's "an
inert daemon is not acceptable" bites hardest.

### 5.1 The current guard is inert for a reason that has nothing to do with A-1

**Measured on this host, right now, with the working-tree code:**

| Configuration | Killable |
|---|---|
| Working tree, full rule (age gate 3600 s) | **0** |
| Working tree, full rule (age gate 900 s = floor) | **0** |
| Working tree, **A-1 removed**, age gate 3600 s | **0** |
| Working tree, **A-1 removed**, age gate 900 s | **0** |
| Working tree, **A-1 removed**, age gate **0** | **25** (all of them statusline captures aged 0–10 s) |

Read the last two rows together: with the age gate removed entirely, exactly **25** processes
become killable, and every one of them is a `aimaestro-statusline-capture.sh` / `agentlenspro
statusline` process aged **0–10 seconds**. The host currently has **zero** shape-matching
processes older than 900 s. The "0 of 37" is therefore caused by the **age gate** (and by the
fact that the shape-matching population on this host is entirely transient statusline
capture scripts, not long-lived hogs) — not by A-1.

That does not make A-1 harmless. A-1 is still *logically* the negation of the ancestry channel
(so that channel can never produce a kill), and it is still the clause that would misread a
live Claude Desktop session as abandoned. Both of your stated diagnoses are correct **as
statements about the rule**. But the *measured* inertness has a different cause, and a fix
aimed at A-1 alone would leave the daemon inert for the same reason it is inert now. This is
the most important finding in this memo, because the fix that "gets the polarity right" and
the fix that "makes the daemon useful" are not the same change, and the request treats them as
one.

### 5.2 The shape allowlist is the real usefulness bottleneck

`RUNAWAY_SHAPES` contains eight patterns, and on this host the *only* processes matching them
are transient statusline capture scripts and (occasionally) a `pytest`. The genuine memory
hogs — `alcore serve` 1 545 MB, `expo start` 1 375 MB, `tsx server.mjs`, `rust-analyzer`,
`pyright-langserver` — match **none** of them, so they are never candidates no matter how the
polarity is fixed. Under the owner's directive most of these are *correctly* out of scope
(a user's `expo start` is the user's work), but the janitor's own `alcore serve` (an
`agentlenspro` service started from a Claude session, `CLAUDE_PID=27435`, alive) is arguably
in scope.

So the honest statement is: **the kill path is currently unreachable on this host for two
independent reasons — the age gate (transient shapes) and the shape allowlist (no long-lived
shape in the list).** Fixing the polarity does not change either.

### 5.3 How to keep the feature useful

Three levers, in order of importance:

**(a) Make the abandonment test a positive owner-liveness test, not a tree inference.**
`CLAUDE_PID` is the mechanism (§1.1, §1.2). It is positive, it survives reparenting, and it
turns "is the session alive" into a single `os.kill(pid, 0)`-style existence check against the
live OS.

**(b) Re-examine the age gate against the actual population.**
The age gate at 900 s floor / 3600 s default is calibrated against a population of
*transient* statusline captures, so it is not measuring what it thinks. If the real runaway
class is long-lived (watchers, dev servers, esbuild services, pyright), the gate should be
calibrated against *those*, and the shape list should contain them. Concretely, the shapes
that measured as long-lived and Claude-owned on this host are: `tsx server.mjs` (39 388 s,
orphaned, dead owner 20716), `node --require .../ai-maestro/...` (39 388 s, same dead owner),
and `alcore serve` (reparented, `CLAUDE_PID` alive). `esbuild --service` (39 388 s, dead
owner) is another.

**(c) Keep the "refused alert" tier as the usefulness backstop — and widen it.**
`select_refused_alert` already exists precisely for this: it reports the largest process the
guard will not kill, so standing down is not silence. Right now it only alerts on processes
that are *forbidden clients or interactive claude* (`is_forbidden_client(...) or
is_interactive_claude(...)`) — i.e. it alerts on the two categories the guard refuses by
*policy*, and is silent about the far more common category: a huge process that is simply
*unattributed* or *not yet abandoned*. On this host the largest such process is `alcore serve`
at 1 545 MB — and if the guard had been enabled and the host had been critical, the owner
would have heard **nothing**, because `alcore serve` is neither a forbidden client nor an
interactive claude. That is a real reporting hole and it is worth fixing in the same pass:
the alert should fire for the largest process that the guard *refused for any reason*, with
the refusal reason attached. That keeps the feature honest and useful even when the kill path
correctly refuses, which is the answer to "the owner will not accept an inert daemon" — the
daemon must never be silent, and it must say *why* it stood down.

I would make (c) a first-class part of the change rather than a side effect, because it is the
only mechanism that guarantees the owner learns about the runaway even when the kill path
refuses. It is also the cheapest to verify.

---

## 6. Q5 — Minimum change to the shipped code

Below, in order, with the failure direction of each clause. Names are the shipped ones
(`scripts/lib/runaway_guard.py`).

### Step 0 — Fix the diagnosis before touching code (no code change)

Re-measure the killable count with A-1 removed and the age gate removed, on a host that
actually has a long-lived shape-matching process. The current host does not (§5.1), so
**every number the request cites ("0 of 37", "down from 31") is currently un-reproducible on
this host** — with the age gate at its shipped default the working tree selects 0, and so does
the pre-A-1 rule, because there is no shape-matching process older than 900 s right now. Any
test that asserts "the fix makes it killable again" written against this host would be
**vacuous** (and would violate the project's "a test must be able to fail against its defect"
rule). Build the fixture from a synthetic process table, not from a live host snapshot.

### Step 1 — `CLAUDE_ENV_MARKERS`: add the owner-pointer marker

`CLAUDE_ENV_MARKERS` is a tuple of *names*. `CLAUDE_PID` must be readable as a **value**, so a
boolean marker test is not enough.

**Change:** introduce a separate parse step. The existing `has_claude_env(pid) -> bool` reads
`ps eww -o command= -p <pid>` and scans for `NAME=value` tokens. Add a sibling that returns
the parsed pid of `CLAUDE_PID`. Keep `has_claude_env` for attribution (it is correct as
written) and add the owner lookup separately, so neither function lies about what it does.

**Failure direction:** if the env read fails, the owner is **UNKNOWN**, not "no owner". An
unknown owner must never be treated as a dead owner.

### Step 2 — Replace `is_abandoned`'s negative ancestry test with positive owner liveness

`is_abandoned(row, ancestry)` currently returns `claude_ancestor(...) is None`, which is the
logical negation of the ancestry attribution channel. Replace it with a function whose contract
is: **"the Claude owner of this process is positively identified and is NOT alive."**

Proposed shape:

```
def is_abandoned(row, ancestry, *, owner_pid=None) -> bool
    owner = owner_pid if owner_pid is not None else claude_owner_pid(row, ancestry)
    if owner is None:  return False   # UNKNOWN owner -> never abandoned (safe)
    return not pid_alive(owner)       # owner identified and provably gone
```

where `claude_owner_pid` resolves, in order: the `CLAUDE_PID` from the env probe; else the
nearest `claude`-family ancestor (case-insensitive basename, so `Claude` Desktop counts);
else **None** (unknown).

**Failure direction:** every unknown → **not abandoned** (refuse the kill). Only a positively
identified, positively dead owner yields "abandoned". This is the polarity the directive asks
for.

**Do not delete `claude_ancestor`** — it is still the fallback owner-resolution when
`CLAUDE_PID` is absent, and it is still the interactive-session protection. But it must stop
being the *negation* of attribution. Its role changes from "the test" to "one way to find the
owner".

### Step 3 — `is_killable`: reorder so ownership precedes abandonment, and re-scope clause 8

Current clause 8 is `return is_abandoned(row, ancestry)`. The reordering matters for two
reasons: (i) the new `is_abandoned` needs the owner pid, which the env probe produces, so the
probe result should be threaded in rather than re-read; (ii) the new rule requires the owner
to be *identified* before it can be *dead*, and an unidentified owner must be refused
explicitly rather than by accident.

Proposed clause sequence (each is a refusal, i.e. each fails SAFE):

1. protected pid → refuse.
2. janitor's own installation → refuse.
3. **ownership not proven** (no Claude env marker AND no `claude`-family ancestor) → refuse. *(This is the "PROVEN Claude-owned" half of the directive; it is currently clause 7 and should stay a hard gate.)*
4. forbidden client (the name list) → refuse. *(Now a second line of defence, not the only one — §3(c).)*
5. interactive `claude` / Claude Desktop session → refuse.
6. shape allowlist → refuse if not matched.
7. age gate (floor 900 s) → refuse if too young.
8. **owner not positively identified** → refuse (UNKNOWN). *(New, explicit.)*
9. **owner alive** → refuse. *(The new abandonment test.)*

Note what changes relative to today: step 3 becomes the primary gate (ownership first), and
abandonment becomes the last clause with a positive contract. Today the ordering is
attribution-then-negated-attribution, which is the bug.

### Step 4 — `claude_ancestor`: make the basename test case-insensitive and family-aware

Today: `os.path.basename(words[0]) in ("claude", "claude.exe")` — case-sensitive, lowercase
only. `Claude` Desktop is not matched. Change to a case-insensitive comparison against the
Claude-family executable set, and additionally accept a path containing the Claude Desktop
bundle id `com.anthropic.claudefordesktop` (and its helpers), which is the *stable* identifier
on macOS (§3(a)).

**Failure direction:** a Desktop session that is live must be protected (this is the
requirement). A Desktop session that is dead must be killable (the feature's usefulness for
the owner's own Desktop work). Both are handled by the owner-liveness test, not by the
basename test — the basename test only needs to *identify* the owner.

### Step 5 — `is_forbidden_client`: leave the list, but stop depending on it

No change to `_FORBIDDEN_EXECUTABLES` is required for safety once step 3's ownership gate is
real (§3(c)). The list should stay (it is a policy statement about third-party software, and
it protects the *user's* foreign-client work from a scenario where that work was somehow
launched from a Claude shell — the inheritance case the module docstring already names). It
should no longer be the *sole* protection, and it does not need to be exhaustive.

**Failure direction:** a missing entry is a *performance* bug (a foreign client that was
launched from a Claude shell and is genuinely orphaned may be killed) — hmm, that is a safety
direction, not performance. Correct statement: with a *complete* ownership proof requirement,
a foreign client's process launched from a Claude shell **is** Claude-owned by the directive's
own words ("indirectly"), so killing it is correct. The name list's remaining job is to protect
a foreign client **not** launched from Claude, which the ownership gate already does. So a
missing entry is a *performance* bug: the guard refuses (via "not proven Claude-owned") a
process it could have killed. That is the correct direction. — I am recording this explicitly
because the direction matters and it is easy to get backwards.

### Step 6 — Widen `select_refused_alert` to every refusal, with a reason

`select_refused_alert` today selects only processes refused by `is_forbidden_client` or
`is_interactive_claude`. Change it to select the largest process refused by **any** kill-path
clause, and carry the reason. §5.3(c) explains why: on this host, `alcore serve` at 1 545 MB
is the largest real hog and the guard would have been **silent** about it.

**Failure direction:** this path has no kill surface, so it fails safe by construction.

### Step 7 — Tests that can actually fail

The project requires that a test be able to fail against its defect. Concretely:

- A test for the new abandonment rule must construct a process whose `CLAUDE_PID` owner is a
  **dead** pid, with **no** `claude`-family ancestor anywhere in the chain, and assert it is
  killable. Under the current code this fails (no `claude` ancestor ⇒ the ancestry channel
  cannot attribute it ⇒ clause 7 refuses it). That is the defect-failing test.
- A test for the polarity must assert that a process whose `CLAUDE_PID` owner is **alive** is
  refused, even when every other clause passes, and even when the age gate is at its floor.
  This is the one the A-1 rule broke, and it must be expressible without the age gate masking
  it.
- A test for the Desktop case must construct a chain whose root is a process named `Claude`
  (capital C) and assert it is **not** treated as an unrelated/unknown root. Under the
  candidate fix this test fails; under the current code the *killability* assertion is
  vacuous (the case-sensitive basename means no `claude` ancestor is found, so the process
  reads as "abandoned" and would be killed) — that is precisely defect (b) in the request, and
  the test must assert it.
- A test for the forbidden-client direction: a `late` process with **no** Claude owner
  evidence must be refused by the **ownership** clause, not by the name list. Build it so the
  name list is not what refuses it (e.g. by using a name not on the list), so the test proves
  the structural rule and not the list. Without that, the test is vacuous.

---

## 7. The single most dangerous pitfall

**The candidate fix will make the daemon permanently inert, and it will do so in a way that
looks like a working safety rule.**

The root of every process tree on macOS is `launchd`. Under "walk to the root, require a
Claude-family root, refuse an UNRECOGNISED root", the root is essentially never a Claude
family process, so *every* candidate is refused — including precisely the orphaned,
reparented, Claude-owned processes the feature was built to kill. The guard would report
"no candidate, standing down" and look prudent while being unable to act, ever, against
anything.

The pitfall is compounded by three factors that make it hard to see:

1. The rule is **self-consistently safe** — every refusal has a defensible-sounding reason
   ("unrecognised root", "unknown ownership", "fail toward safety"), so a code review reads it
   as correct.
2. The feature is **default-off**, so nothing fails loudly; the guard would only reveal
   itself as inert at the moment the host actually needs it — which is the worst possible
   time.
3. The measured 0-of-37 in the request is **already** an inertness symptom, but its cause is
   the age gate and the shape allowlist, not A-1. So fixing A-1 alone will produce **no
   observable change in killable count**, which is exactly what a wrong fix looks like.

The check that catches it, and that should be a test in the change itself: **there must exist
at least one fixture process that is Claude-owned, orphaned (owner dead), long-lived, and
shape-matching, and the rule must select it.** If no such fixture can be built, the rule is
wrong regardless of how safe it reads.

**Second-order pitfall, worth one line:** a rule that only ever *refuses* will not be
noticed, and the owner has explicitly said an inert daemon is not acceptable. The
`select_refused_alert` widening (Step 6) is the mitigation: it makes the daemon's *silence*
impossible, and it does so without touching the kill surface.

---

## 8. Summary of the recommendation

1. **Polarity:** adopt "kill only if PROVEN Claude-owned AND the owner is PROVEN dead". The
   candidate's polarity is right.
2. **Mechanism:** reject root-walking; use `CLAUDE_PID` (measured on this host: present on 48
   processes, points at the owning `claude`, survives reparenting, and already has a
   live-dead split on this very machine) as the owner pointer, with the `claude`-family
   ancestor as the fallback owner resolution.
3. **Family identification:** case-insensitive `claude`/`Claude` basename plus the
   `com.anthropic.claudefordesktop` bundle id for Desktop; the forbidden-client name list
   stays, but as a non-load-bearing second defence.
4. **Usefulness:** re-calibrate the age gate and the shape allowlist against the actual
   long-lived population (the real orphans on this host are `tsx`/`node --require`/
   `esbuild --service` children of dead owner 20716, all 39 388 s old, none of which match
   `RUNAWAY_SHAPES`), and widen `select_refused_alert` to every refusal so the daemon is never
   silent.
5. **Diagnosis first:** the "0 of 37" is currently caused by the age gate and the shape list,
   not by A-1. Re-measure on a host with a long-lived shape-matching process, and build the
   tests from synthetic process tables so they are not vacuous.
6. **One owner question worth asking (non-blocking):** should Claude Desktop descendants be
   in the kill scope? The directive hedges. Default: identify the Desktop family positively,
   and let the owner-liveness test decide; Desktop is not running on this host today, so the
   decision has no live consequence either way.
