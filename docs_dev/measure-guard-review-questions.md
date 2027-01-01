# MEASURE — the runaway-guard review's eight questions

Repo: `<repo>`
Date: 2026-10-20. Read-only measurement; no file was edited.

---

## Q1 — DEAD-SYMBOL SWEEP

`drift_parts`, `REPEAT_S`, `MAX_MSG_CHARS` are deleted from `scripts/lib/runaway_alert.py`.

### Is there any caller outside the deleted definitions?

**NO — for the three names as they existed in `runaway_alert.py`.** Every hit outside the
deleted definitions belongs to a DIFFERENT module with its own identically-named symbol:

| hit | file:line | what it is |
|---|---|---|
| `rotator_alert.drift_parts(root, time.time())` | `scripts/dispatch.py:2282` | `rotator_alert`'s own `drift_parts` (`scripts/lib/rotator_alert.py:328`) — a different module, still present and still called. |
| `rotator_alert.py:28` | `scripts/lib/rotator_alert.py:28` | `DEBOUNCE_S = 3600  # 2nd notification of an unchanged condition after 1 h; later ones use REPEAT_S` — rotator's own `REPEAT_S` (`:48`, value 86400). |
| `rotator_alert.py:48` | `scripts/lib/rotator_alert.py:48` | `REPEAT_S = 86400` — rotator's. |
| `rotator_alert.py:265`, `:269` | `scripts/lib/rotator_alert.py:265,269` | rotator's use of its own `REPEAT_S`. |
| `findings_ledger.py:76` | `scripts/lib/findings_ledger.py:76` | `MAX_MSG_CHARS = 120` — the LEDGER's own constant, a different module. |
| `findings_ledger.py:238`, `:318` | `scripts/lib/findings_ledger.py:238,318` | `msg = _clean(entry.get("msg", ""), MAX_MSG_CHARS)` — the ledger's own. |
| `_BOARD_NUDGE_REPEAT_S` (×3) | `scripts/dispatch.py:4203, 4233, 4302` | a differently-named constant. |
| `CLAUDE_PLUGIN_OPTION_TOKEN_BUDGET_REPEAT_S` (×3) | `tests/test_pre_tool_token_budget.py:46`, `scripts/hooks/pre-tool-token-budget.py:42, 520` | a differently-named env var. |
| `ra.drift_parts(root, NOW)` (×3) | `tests/test_rotator_alert.py:554, 568, 578` | the ROTATOR's `drift_parts`, where `ra` is the rotator module. |
| `test_drift_parts_excludes_all_owner_conditions` | `tests/test_rotator_alert.py:540` | rotator test. |
| `docs/dispatch.py:2260` (comment) | `scripts/dispatch.py:2260` | a prose mention: "The alert file is only ever written/cleared by the daemon; `drift_parts` also" — the rotator's. |
| the new test | `tests/test_runaway_guard.py:1205, 1209, 1212, 1214, 1223` | the A-5 removal test added by this change. |
| card prose | `design/tasks/TRDD-20261020_190756+0200-ZIKYQQY0-...md:36` | the card's own A-5 text. |
| wikimem prose | `.claude/project/memory/host-resource-pressure.md:64, 66` | "rotator_alert.drift_parts" — the rotator's. |

**The `runaway_alert` module's importers** (every one of them, whole repo):

- `scripts/daemon.py:1174` — `import runaway_alert as ral` (lazy, inside the runaway-guard chore).
- `scripts/dispatch.py:2214` — `import runaway_alert` (lazy, inside `_phase_runaway_alert`).
- `scripts/dispatch.py:2218` — `runaway_alert.pending_kills(root, time.time())`.
- `scripts/dispatch.py:2240` — `runaway_alert.format_line(kill)`.
- `tests/test_runaway_guard.py:41` — `ra = _load("runaway_alert_under_test", "runaway_alert.py")`.
- `tests/test_keepalive_stage.py:97` — a prose mention.

**Verdict: no caller of the three deleted symbols survives.** The two live importers of
`runaway_alert` use only `pending_kills` and `format_line`, both of which the diff KEEPS.

### Git history

```
$ git log --oneline -S 'drift_parts' -- scripts/lib/runaway_alert.py
e67f9b0c feat(daemon): the runaway-kill beat — detect host exhaustion and kill what Claude Code caused (TRDD-5G66S0HK)
```

**ONE commit ever touched it** — the commit that INTRODUCED it. So `drift_parts` was born
dead and died dead; it was never referenced in any commit other than its own introduction.

At that commit, `git grep -n "drift_parts" e67f9b0c -- scripts tests` shows:
- `e67f9b0c:scripts/lib/runaway_alert.py:160` — the definition itself.
- every other hit is `rotator_alert.drift_parts` (a different module).

### The `ack` claim

```
$ git show e67f9b0c:scripts/lib/runaway_alert.py | grep -n "def \|ack"
52:def _read_json(path: Path) -> dict:
64:def kill_record(
91:def record_kill(root: Path, record: dict) -> None:
95:    `ack` clears it. A kill that nobody reads is still on disk, so the
122:def pending_kills(root: Path, now: float) -> list[dict]:
138:def format_line(kill: dict) -> str:
160:def drift_parts(root: Path, now: float) -> list[str]:
163:    A kill is printed ONCE: the daemon's file is cleared by `ack` after
```

**VERIFIED: there is NO `ack` function in the original module** — the four functions are
`_read_json`, `kill_record`, `record_kill`, `pending_kills`, `format_line`, `drift_parts`.
The word "ack" appears ONLY inside the two docstrings the diff corrects. The A-5 finding is
accurate: the docstring described a mechanism that was never written.

---

## Q2 — CALL SITES AND THE VALUES PASSED

All four calls live in `scripts/daemon.py`. The two at 1087/1112 belong to the DIFFERENT
`memory-guard` chore (`mg` = `scripts/lib/memory_guard.py`); the runaway-guard chore's calls
are at 1208/1241/1261.

### The KILL path — `scripts/daemon.py:1241`

```python
    victim = rg.select_victim(
        rows,
        protected_pids=protected,
        min_etime_s=min_age,
        ancestry=ancestry,
    )
```

`min_age` origin — `scripts/daemon.py:1202-1206`:

```python
    min_age = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_RUNAWAY_ETIME_S"),
        rg.DEFAULT_RUNAWAY_ETIME_S,
    )
```

`state.plugin_option` (`scripts/lib/state.py:604-614`): the real env var wins, else the
settings mirror `_SETTINGS_OPTIONS`, else the passed default.
`rg.DEFAULT_RUNAWAY_ETIME_S = 3600` (`scripts/lib/runaway_guard.py:122`).

**→ the KILL path's effective age is 3600 s, UNLESS `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_RUNAWAY_ETIME_S`
is set. It is not set anywhere on this host (Q3). With the new floor, the effective gate is
`max(3600, 900) = 3600`.**

### The ALERT path — `scripts/daemon.py:1261`

```python
            hog = rg.select_refused_alert(
                rows, protected_pids=protected, min_etime_s=min_age,
                min_rss_kb=alert_rss_kb,
            )
```

**SAME `min_age` variable — 3600 s.** This is the value the new `r.etime_s >= min_etime_s`
clause now applies. Consequence: the alert path will now refuse any hog younger than ONE
HOUR, where before the change it had no age gate at all. A 9 GB `codex --serve` that is 10
minutes old is no longer reported. (The review's finding 3 is confirmed against the real
caller.)

`alert_rss_kb` origin — `scripts/daemon.py:1255-1259`: `state.plugin_option(
"CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ALERT_RSS_KB")`, default `rg.DEFAULT_ALERT_RSS_KB` =
`4 * 1024 * 1024` (`scripts/lib/runaway_guard.py:130`).

### `host_pressure` — `scripts/daemon.py:1208`

```python
    pressure = rg.host_pressure(
        min_free_mb=min_free_mb,
        swap_pct_bar=swap_pct_bar,
        swapfiles=swapfiles,
        compressor_pct=compressor_pct,
    )
```

Origins (`scripts/daemon.py:1180-1201`), all `state.plugin_option(...)` with a
`state.coerce_int` wrapper and a `rg.DEFAULT_*` fallback:

| parameter | env var | default | default at |
|---|---|---|---|
| `min_free_mb` | `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_MIN_FREE_MB` | `1024` | `runaway_guard.py:100` |
| `swap_pct_bar` | `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_SWAP_PCT` | `95` | `runaway_guard.py:101` |
| `swapfiles` | `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_SWAPFILES` | `32` | `runaway_guard.py:102` |
| `compressor_pct` | `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_COMPRESSOR_PCT` | `60` | `runaway_guard.py:103` |
| `min_etime_s` (both paths) | `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_RUNAWAY_ETIME_S` | `3600` | `runaway_guard.py:122` |

**NOTABLE: the new `compressor_segment_pct` parameter of `host_pressure` is NOT passed by
the daemon.** It therefore takes its own default, `DEFAULT_COMPRESSOR_SEGMENT_PCT = 90`
(`runaway_guard.py:129`) — which happens to be the intended value, so the behaviour is
correct, but the bar is NOT configurable while every other bar is. That is an inconsistency
the change introduced and did not close.

### The memory-guard chore's calls (a different feature, for completeness)

- `scripts/daemon.py:1087` — `mg.select_victim(rows, protected_pids=protected, min_etime_s=min_age)`,
  where `min_age` (`:1084-1086`) is `state.plugin_option("..._MEMORY_GUARD_..._ETIME_S")`
  with default `mg.DEFAULT_RUNAWAY_ETIME_S` — `scripts/lib/memory_guard.py`'s own constant,
  NOT `runaway_guard`'s.
- `scripts/daemon.py:1112` — `mg.select_refused_alert(...)`, the memory-guard's own.

---

## Q3 — THE RUNAWAY CHORE'S ENABLEMENT

**Registration and body: `scripts/daemon.py:1171-1178`.**

```python
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED", False):
        return
    try:
        import runaway_alert as ral  # noqa: PLC0415 - lazy: only this chore needs it
        import runaway_guard as rg  # noqa: PLC0415 - lazy: only this chore needs it
    except Exception:  # noqa: BLE001 - a missing module must not break the daemon
        return
```

**The env var is `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED`, default `False`.**
`state.is_truthy_env` (`scripts/lib/state.py:645-658`): empty/unset → the default; otherwise
`false`/`0`/`no`/`off` (case-insensitive) → False, anything else → True.

**The chore is DEFAULT-OFF.**

### Every hit of that variable name, whole repo + installed data dir + environment

| where | file:line | what |
|---|---|---|
| repo | `scripts/daemon.py:245` | a comment: "CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED is set." |
| repo | `scripts/daemon.py:1171` | the gate above. |
| repo | `scripts/daemon.py:3447` | a comment: "CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED. NOT background: it must" |
| repo | `tests/test_host_pressure_gate.py:475` | `monkey.setenv("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED", "1")` |
| repo | `tests/test_runaway_guard.py:518` | `monkeypatch.delenv(..., raising=False)` |
| repo | `tests/test_runaway_guard.py:539` | `monkeypatch.setenv(..., "1")` |
| repo | `design/tasks/TRDD-20261020_131538+0200-5G66S0HK-...md:62` | the card's "WHAT IS STILL OPEN" paragraph: "The opt-in switch is CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED and it is OFF; the owner must set it." |
| installed plugin DATA dir | — | **ZERO hits** (`grep -rn` over `~/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/` → no output) |
| `~/.claude/settings.json` | — | **ZERO hits** for `RUNAWAY` |
| `.claude/settings.local.json` (repo) | — | exists (303 bytes, Sep 29); **ZERO hits** for `RUNAWAY` |
| the live environment | — | **ZERO hits** (`env | grep -i runaway` → no output) |

**CONFIRMED: the enablement variable is set NOWHERE — not in the environment, not in any
settings file, not in the installed data dir. The runaway-kill chore does not run on this
host today.**

---

## Q4 — THE ENVIRONMENT PROBE

**`scripts/lib/runaway_guard.py:821-872`.** The full body:

```python
def has_claude_env(pid: int) -> bool:
    """True iff the process's OWN environment carries a Claude marker.
    ...
    """
    try:
        out = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["ps", "eww", "-o", "command=", "-p", str(pid)],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if out.returncode != 0:
        return False
    for token in out.stdout.split():
        name, sep, _value = token.partition("=")
        if sep and name in CLAUDE_ENV_MARKERS:
            return True
    return False
```

**The markers — `scripts/lib/runaway_guard.py:136-142`:**

```python
CLAUDE_ENV_MARKERS = (
    "CLAUDECODE",
    "CLAUDE_PROJECT_DIR",
    "CLAUDE_PLUGIN_DATA",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_CHILD_SESSION",
)
```

**How it reads them:** `ps eww -o command= -p <pid>` — the environment is appended to the
command line in the SAME read, and only a `NAME=value` token counts (the bare word is
argv). A failed read returns `False` (not attributed).

### INFERENCE (clearly labelled — this is my reading, not a code fact)

**The probe CANNOT distinguish a process started by a different AI client, whenever that
client was launched from a shell that Claude Code itself started.**

The reason is visible in the code: the probe looks at the process's **inherited
environment**, and environment variables are inherited down the whole process tree. The
docstring at `:849-855` states the inheritance explicitly ("The environment is INHERITED, so
a marker means the process DESCENDS FROM a Claude Code session ... a terminal the user
opened FROM INSIDE a session, and everything they run in it, DOES carry the markers — that
is the same inheritance, one generation further down").

So a `codex` launched from a shell that a Claude Code session started carries
`CLAUDECODE=1` and is therefore attributed by `has_claude_env` as Claude-descended.

**What saves it: `is_forbidden_client` (`:210-...`) is checked BEFORE attribution in
`is_killable`, and it matches the executable basename or a path segment.** So a `codex`
process is refused by the name list regardless of the env probe.

**The consequence that matters for the review's "class vs name list" point:** the env probe
attributes ANY descendant of a Claude-spawned shell — including a `codex`/`copilot`/`late`
spawned from one — and the ONLY thing that refuses it is the NAME LIST. A client that is
not on the list and is launched from a Claude-spawned shell is BOTH env-attributed AND
(per the new abandonment rule) very likely to read as "abandoned", because it has no live
`claude`-named ancestor. That is the compound the review named, and it is confirmed by the
code.

**A second, subtler inheritance hole:** the marker `CLAUDE_PLUGIN_DATA` is on the janitor's
OWN processes (they are launched by the daemon, which runs under a Claude-spawned shell
with the plugin's env). That is one more reason the janitor-self exclusion (A-6) is
load-bearing.

---

## Q5 — THE ANCESTRY TABLE'S PROVENANCE

**Two SEPARATE `ps` calls.** `scripts/daemon.py:1232-1235`:

```python
    rows = rg.snapshot_processes(str(snapshot))
    ancestry = rg.snapshot_ancestry(str(ancestry_snapshot))
```

- `snapshot_processes` (`runaway_guard.py:1179-1197`) runs
  `ps -axo pid,ppid,rss,etime,command` into a file, then `parse_ps_snapshot`
  (`:401-419`) → `list[ProcRow]`. Malformed lines are SKIPPED (`if len(parts) < 5: continue`).
- `snapshot_ancestry` (`runaway_guard.py:1200-1219`) runs
  `ps -axo pid=,ppid=,command=` into a SEPARATE file, then `parse_ps_table`
  (`:944-956`) → `dict[int, (ppid, command)]`. Malformed lines are SKIPPED too
  (`if len(parts) < 3: continue`).

**So the answer to "same snapshot or not" is: NO — two separate `ps` invocations, taken
microseconds apart.** Their own docstring says so: "A SECOND snapshot, for the ancestry
channel. It is a separate call because the two tables want different column sets"
(`:1203-1206`).

### Can a row's pid be absent from the ancestry table?

**YES — and there are FOUR distinct reasons, only one of which is exotic:**

1. **The two `ps` calls are not simultaneous.** Between call 1 and call 2 a process can
   start or exit. A process that started in the gap is in the ancestry table but not in
   `rows` (harmless). A process that EXITED in the gap is in `rows` but not in the ancestry
   table — **and `is_abandoned` then returns `False` ("unknown"), so it is refused. SAFE
   direction.**
2. **A malformed row in the ancestry parse.** `parse_ps_table` skips any line that does not
   split into 3 fields, or whose pid/ppid do not parse as ints. `ps` output for a process
   whose command line contains a NEWLINE is split across lines — the first fragment parses,
   later fragments do not, and the pid can be lost. **This is the realistic way a live pid
   goes missing from the ancestry table.**
3. **A `ps` failure.** `snapshot_ancestry` returns `{}` on a non-zero exit or an
   `OSError`/`SubprocessError` (`:1214-1219`). Then the table is EMPTY and every row is
   "not abandoned" — nothing is killable. **SAFE direction**, and the A-1 empty-table guard
   is exactly right here.
4. **A row filtered out of `rows` but present in ancestry** — the reverse, harmless.

**So the asymmetry is safe in every case: a missing ancestry row makes the guard REFUSE,
never KILL.** The empty-table property the A-1 worker implemented is the load-bearing
protection, and it is correct.

**The important consequence, though:** the two tables disagreeing is the NORMAL case at
the margins, and the guard's behaviour there is "never kill". Combined with the review's
"31 → 0 killable" measurement, the guard is inert on this host.

---

## Q6 — CLAUDE DESKTOP

### Repo grep

`grep -rn "Claude.app|Claude Helper|claude-desktop|Claude Desktop|Electron"` over the repo
(py/md/json/sh) returns hits ONLY in:

- `design/tasks/TRDD-20260826_140612+0200-A70YJLXN-...md:132` — "iTerm/tmux/ai-maestro
  panes, missing Terminal.app / headless `-p` / Claude Desktop sessions".
- `design/tasks/TRDD-20260826_140612+0200-A70YJLXN-...md:174` — "Claude Desktop sessions
  that can still raise the flag)".
- `tests/test_electron_security_patterns.py` (×7) — unrelated pattern-coverage tests.
- `tests/test_js_bundler_patterns.py:311` — "Tauri / Electron targets are not public — suppress".
- `scripts/lib/oauth_device_flow_patterns.py:262, 752` — unrelated.
- `scripts/lib/row_level_encryption_patterns.py:348` — unrelated.
- `scripts/lib/js_bundler_patterns.py:216, 925` — unrelated.
- `scripts/lib/ticket_proposal.py:315` — unrelated.
- `design/refused/…` and `design/proposals/…` — unrelated prose.

**There is NO handling of the Claude Desktop app in the janitor's runtime code** — no
special case, no exclusion, no identifier.

### Is it installed on this machine?

```
$ ls -d "/Applications/Claude.app"
/Applications/Claude.app
$ ls "/Applications/Claude.app/Contents/MacOS"
Claude
```

**CLAUDE DESKTOP IS INSTALLED. Its executable in `Contents/MacOS` is named `Claude` — a
CAPITAL C.** There is exactly one binary in that directory; no `Claude Helper` binaries are
exposed there (they live inside `Contents/Frameworks/…/Helpers/`, which the janitor's code
never inspects).

**Is it RUNNING?** `ps -axo … | grep "[C]laude.app"` → **no output**. The desktop app is
installed but not currently running.

### The case-sensitivity consequence — VERIFIED IN CODE

`claude_ancestor` (`runaway_guard.py:897`):

```python
        words = parent[1].split(None, 1)
        if words and os.path.basename(words[0]) in ("claude", "claude.exe"):
            return ppid
```

**The comparison is CASE-SENSITIVE and accepts only the lowercase `claude` / `claude.exe`.**
The Desktop app's executable is `Claude` (capital C) — **so a Claude Desktop process is NOT
recognised as a Claude-family ancestor by the ancestry channel.**

The same holds for `state.is_claude_command` (`scripts/lib/state.py:1041-1042`), which is
byte-for-byte the same rule, and for `_CLAUDE_ANYTHING` (`runaway_guard.py:329`),
`re.compile(r"(?:^|/|\s)claude(?:\s|$)")` — also lowercase-only, so the INTERACTIVE-session
check does not match `Claude` either.

**CONSEQUENCE (verified against the code, and it is the review's biggest finding):** under
the NEW abandonment rule, a process descended from the Claude **Desktop** app has
(a) no lowercase-`claude` ancestor, so it reads as ABANDONED, and (b) if it is
env-attributed (the Desktop app's children inherit the Claude env markers) and
shape-matching (`pytest` / `uv run pytest` — both on the allowlist), it is KILLABLE.
**The owner explicitly named Claude Desktop as in-scope ("also claude desktop, if it is
possible to handle those sessions too"). Nothing in the change protects it, and no test
covers it.**

**Two caveats that reduce but do not remove the severity:**
- The Desktop app is not currently running, so there is no live victim on this host today.
- The owner called Desktop handling conditional ("if it is possible to handle those
  sessions too"), so a fix may legitimately be scoped to "Desktop is not a target at all".

**But the same lowercase-only rule ALSO covers the OTHER side:** every live `claude`
session on this host is lowercase, so the ancestry channel works for Claude Code — the
failure is specific to Desktop.

---

## Q7 — THE CLAUDE-FAMILY NAME MATCH

### The ancestor test

`scripts/lib/runaway_guard.py:874-901` (`claude_ancestor`), the deciding lines at `:896-898`:

```python
        words = parent[1].split(None, 1)
        if words and os.path.basename(words[0]) in ("claude", "claude.exe"):
            return ppid
```

- **Case-sensitive: YES** (a plain `in` on a tuple of lowercase strings).
- **Accepted basenames: exactly `"claude"` and `"claude.exe"`.** Nothing else.
- It matches only **argv[0]'s basename** — the first whitespace-separated word of the
  parent's command line — not any path segment and not a substring.
- The walk stops at pid <= 1, a cycle, a missing parent, or 64 levels (`:891`, `:884-901`).

The identical rule exists as `state.is_claude_command` (`scripts/lib/state.py:1033-1042`)
and `state.claude_ancestor_pid` (`scripts/lib/state.py:1046-1070`), which is the pre-existing
helper the card said to reuse.

### The interactive-session test

`scripts/lib/runaway_guard.py:799-819`:

```python
def is_interactive_claude(command: str) -> bool:
    ...
    if not _CLAUDE_ANYTHING.search(command):
        return False
    return not CLAUDE_PLUGIN_SUBCOMMAND.search(command)
```

with

```python
_CLAUDE_ANYTHING = re.compile(r"(?:^|/|\s)claude(?:\s|$)")          # :329
CLAUDE_PLUGIN_SUBCOMMAND = re.compile(                              # :794-796
    r"\bclaude\s+plugin\s+(?:marketplace\s+update|update|list)\b"
)
```

**Case-sensitive, lowercase-only** (a bare `re.search` with no `IGNORECASE`). The rule is a
NEGATIVE test: a command that mentions `claude` and is not one of the three plugin
subcommand forms is treated as an interactive session and spared. Note the regex
`(?:^|/|\s)claude(?:\s|$)` — a path segment `/claude` at the END of a string is NOT matched
(`claude` must be followed by whitespace or end-of-string), but `/claude/…` is.

### The forbidden-client test

`scripts/lib/runaway_guard.py:210-250`. The matching algorithm:

```python
    if not command:
        return False
    words = command.split()
    for word in words:
        base = os.path.basename(word).lower()
        if base in _FORBIDDEN_EXECUTABLES:
            return True
        if "/" in word:
            for segment in word.lower().split("/"):
                if segment in _FORBIDDEN_EXECUTABLES:
                    return True
        if segment_has_lm_studio(word):
            ...
```

- The command is split on WHITESPACE.
- Each word's **basename is lowercased** and compared to the list → `codex`, `/usr/local/bin/codex`.
- A word containing a `/` is additionally split into path SEGMENTS, each lowercased and
  compared → `node .../codex/bin/codex.js` matches; `pytest tests/test_codex_pagination.py`
  does NOT (the segment is `test_codex_pagination.py`).
- **So the forbidden-client match is CASE-INSENSITIVE (`.lower()`), unlike the two
  Claude-family checks.** The asymmetry is real: `CODEX` is refused, `Claude` is not
  recognised as Claude-family.

**The full list — `scripts/lib/runaway_guard.py:189-206`:**

```python
_FORBIDDEN_EXECUTABLES: tuple[str, ...] = (
    "codex",
    "codex-app-server",
    "copilot",
    "copilot-agent",
    "aider",
    "cursor",
    "cursor-agent",
    "lm-studio",
    "lmstudio",
    "late",
)
```

**NINE names** after the `late` addition (`late` is the last entry, added by this change).
Plus the separate `segment_has_lm_studio` helper, which covers the "lm studio" spelling
with a space.

**Note: "claude" itself is NOT in the forbidden list, and the Claude-family detection uses
lowercase-only matching while the forbidden list lowercases — so a process named `Claude`
(the Desktop app) is invisible to BOTH families.**

---

## Q8 — THE CONFIGURED RUNAWAY AGE

### The constants

| constant | value | file:line |
|---|---|---|
| `DEFAULT_RUNAWAY_ETIME_S` | `3600` | `scripts/lib/runaway_guard.py:122` |
| `MIN_RUNAWAY_ETIME_S` (new floor) | `900` | `scripts/lib/runaway_guard.py:129` |
| `DEFAULT_MIN_FREE_MB` | `1024` | `scripts/lib/runaway_guard.py:100` |
| `DEFAULT_SWAP_PCT` | `95` | `scripts/lib/runaway_guard.py:101` |
| `DEFAULT_SWAPFILES` | `32` | `scripts/lib/runaway_guard.py:102` |
| `DEFAULT_COMPRESSOR_PCT` | `60` | `scripts/lib/runaway_guard.py:103` |
| `DEFAULT_COMPRESSOR_SEGMENT_PCT` (new) | `90` | `scripts/lib/runaway_guard.py:129` area |
| `DEFAULT_ALERT_RSS_KB` | `4 * 1024 * 1024` | `scripts/lib/runaway_guard.py:130` |

(The memory-guard module has its OWN `DEFAULT_RUNAWAY_ETIME_S` at `scripts/lib/memory_guard.py`,
used by the different `memory-guard` chore — a separate constant, not a shared one.)

### Every configuration site of the runaway age

1. `scripts/lib/runaway_guard.py:1108` — `select_victim(..., min_etime_s: int = DEFAULT_RUNAWAY_ETIME_S, ...)`.
2. `scripts/lib/runaway_guard.py:1138` — `select_refused_alert(..., min_etime_s: int = DEFAULT_RUNAWAY_ETIME_S, ...)`.
3. `scripts/daemon.py:1202-1206` — the runtime override:
   `state.plugin_option("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_RUNAWAY_ETIME_S")` with the
   `DEFAULT_RUNAWAY_ETIME_S` fallback.
4. `scripts/daemon.py:1084-1086` — the MEMORY-guard's own age (a different env var and a
   different constant).

**There is no other configuration surface.** `state.plugin_option` reads the real env var
first, then the settings mirror `_SETTINGS_OPTIONS` (populated from `settings.json`'s `env`
block — see `state.py:604-614` and `load_plugin_options_from_settings`).

### Grep for any configuration of the runaway guard on this host

- `.claude/settings.local.json` (repo, 303 bytes): **ZERO hits for `RUNAWAY`.**
- `~/.claude/settings.json`: **ZERO hits for `RUNAWAY`.**
- The live environment: **ZERO hits** (`env | grep -i runaway` → empty).
- The installed plugin DATA dir: **ZERO hits** for the enablement var; and no settings-file
  mirror entry for the age.

**→ The runaway age is 3600 s everywhere on this host, and the enablement flag is OFF, so
none of these values is live.**

---

## SUMMARY OF THE FIVE DECIDING ANSWERS

- **Q2:** the KILL path and the ALERT path both receive `min_age` = **3600 s**
  (`DEFAULT_RUNAWAY_ETIME_S`, unconfigured). The ALERT path therefore gains a 1-hour age
  floor it never had. `host_pressure`'s new `compressor_segment_pct` is **not** passed by
  the daemon (it takes its own default 90) and is not configurable, unlike every other bar.
- **Q3:** the enablement variable is **`CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED`**,
  default `False`, and it is set **NOWHERE** — not in the environment, not in any settings
  file, not in the installed data dir. The chore is **default-off**.
- **Q4:** the probe reads `ps eww -o command= -p <pid>` and looks for a `NAME=value` token
  whose name is one of `CLAUDECODE`, `CLAUDE_PROJECT_DIR`, `CLAUDE_PLUGIN_DATA`,
  `CLAUDE_CODE_SESSION_ID`, `CLAUDE_CODE_CHILD_SESSION`. It is an **inheritance** test, so
  it cannot distinguish a different AI client launched from a Claude-spawned shell.
- **Q5:** the ancestry table comes from a **SECOND, SEPARATE `ps` call**
  (`ps -axo pid=,ppid=,command=`), not the same snapshot as the rows. A row can be missing
  from it (a process that exited in the gap, a malformed `ps` line, a failed call), and in
  every such case `is_abandoned` returns False — so the failure direction is always
  "refuse", never "kill". The empty-table guard is correct and load-bearing.
- **Q6:** Claude Desktop **IS installed** at `/Applications/Claude.app`, with a single
  binary named **`Claude` (capital C)**. It is **not running** right now. The janitor's
  Claude-family checks are **case-sensitive and lowercase-only**
  (`("claude", "claude.exe")` at `runaway_guard.py:897`; `_CLAUDE_ANYTHING` at `:329`), so
  **a Claude Desktop process is invisible to the ancestry channel** — while the
  forbidden-client check DOES lowercase (`:228`, `:242`). Under the new abandonment rule a
  Desktop descendant would read as ABANDONED, and if env-attributed and shape-matching it
  would be killable. **No repo code handles Desktop at all, and no test covers it.**
