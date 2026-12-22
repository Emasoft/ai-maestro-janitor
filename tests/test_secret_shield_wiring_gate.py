"""hooks/hooks.json may load the secret-shield mod (a "modules" key) only after TRDD-0Y3UW1NF
and TRDD-TEP6F3A3 shipped (TRDD-2V7OAUPE, TRDD-M1218EMH).

TRDD-2V7OAUPE is the card that wires the mod, and it is `blocked-by: [0Y3UW1NF, TEP6F3A3]`.
trdd-drift releases it only when each blocker's column is terminal AND done. This guard refuses
the expected edit (a "modules" key in hooks/hooks.json, the only hooks file the plugin loads while
plugin.json declares none) until each blocker has shipped; it cannot stop someone editing this test.

Two modules entries load no shield code and do not wait for the blockers: ./nudge/register.ts, the
nudge mod alone (TRDD-GOLIQHY3), and ./janitor-mods.ts, which loads hooks/nudge and
hooks/harness-command together because "modules" takes one path (TRDD-O6ZCSAK6). A modules entry loads
its file and everything that file imports, so the tests at the end of this file pin both closures: the
nudge mod imports nothing outside hooks/nudge, and the combined entry nothing outside itself and its two
folders, so neither reaches hooks/secret-shield, hooks/liveness or hooks/janitor-agent. While the blockers
are open this gate lets exactly ["./nudge/register.ts"] or ["./janitor-mods.ts"] through; every other
modules value still waits for them.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO / "scripts" / "lib"))

import trdd_common  # noqa: E402

HOOKS_JSON = _REPO / "hooks" / "hooks.json"
PLUGIN_JSON = _REPO / ".claude-plugin" / "plugin.json"

BLOCKERS = ("0Y3UW1NF", "TEP6F3A3")
WIRING_CARD = "2V7OAUPE"  # the card whose blocked-by the gate also reads

# The nudge mod (TRDD-GOLIQHY3): the folder its modules entry may load from, and that entry.
NUDGE_DIR = _REPO / "hooks" / "nudge"
NUDGE_ENTRY = NUDGE_DIR / "register.ts"

# The combined entry (TRDD-O6ZCSAK6): "modules" takes one path, so this file loads hooks/nudge and
# hooks/harness-command together. It may import from itself and those two folders, nothing else.
HARNESS_COMMAND_DIR = _REPO / "hooks" / "harness-command"
MODS_ENTRY = _REPO / "hooks" / "janitor-mods.ts"
MODS_ENTRY_ROOTS = (MODS_ENTRY, NUDGE_DIR, HARNESS_COMMAND_DIR)

# The two modules values allowed while the blockers are open: the idle-nudge mod alone (what hooks.json
# held before the combined entry; it goes once hooks.json names that one), and the combined entry alone.
# Exact list equality, so an added entry, a reordered list, a string, or another spelling of the path all
# fall back to the blocker gate.
NUDGE_ONLY_MODULES = ["./nudge/register.ts"]
COMBINED_MODULES = ["./janitor-mods.ts"]

# Columns a blocker can sit in without having shipped: each one must keep the mod unwired.
# "completed" is left out of this list and of _SHIPPED below: it is done but not terminal
# today, so trdd-drift never releases a card on it — see TRDD-OEEH2W28.
_NEVER_SHIPPED = ["design", "dev", "blocked", "failed", "cancelled", "superseded", "refused"]
_SHIPPED = ["complete", "published", "live"]


def _releases(column: str) -> bool:
    """True iff a blocker in `column` lets TRDD-2V7OAUPE wire the mod."""
    # The same condition trdd-drift's `_try_unblock` applies to TRDD-2V7OAUPE: its
    # `unblock-when: trdd:<id> terminal` predicates need the terminal set, and its
    # `blocked-by:` hold needs the done set. Calling the shared predicates instead of copying
    # the sets makes this gate follow any change to either one (TRDD-OEEH2W28).
    return trdd_common.is_terminal_column(column) and trdd_common.is_done_column(column)


def wiring_refusal(hooks: dict[str, Any], columns: dict[str, str], blockers: Iterable[str]) -> str | None:
    """Why `hooks` may not load the secret-shield mod yet, or None when it may."""
    if "modules" not in hooks:
        return None
    # TRDD-GOLIQHY3, TRDD-O6ZCSAK6: either of these two entries, alone in the list, loads no shield code (their
    # import closures are pinned by test_nudge_import_closure_stays_inside_hooks_nudge and
    # test_combined_entry_import_closure_reaches_only_its_two_mods), so it does not wait for the blockers.
    if hooks["modules"] in (NUDGE_ONLY_MODULES, COMBINED_MODULES):
        return None
    # A blocker id absent from the board reads as column "": never assume a card shipped.
    pending = [f"TRDD-{uid} (column {columns.get(uid, '')!r})" for uid in blockers if not _releases(columns.get(uid, ""))]
    if not pending:
        return None
    return f"hooks/hooks.json has a 'modules' key, which loads the secret-shield mod, but these blockers of TRDD-2V7OAUPE have not shipped (each needs a column that is both terminal and done): {', '.join(pending)}"


def _repo_columns(root: Path) -> dict[str, str]:
    """uid -> column over every design folder, built exactly as trdd-drift's Pass 1 builds it."""
    column_by_uid: dict[str, str] = {}
    for folder in trdd_common.DESIGN_FOLDERS:
        for _scope, card in trdd_common.trdd_files(folder, str(root)):
            uid = trdd_common.extract_uid(card.name)
            if uid is not None and uid not in column_by_uid:
                _, column = trdd_common.parse_trdd_state(card)
                column_by_uid[uid] = column
    return column_by_uid


def _card_blockers(root: Path) -> tuple[str, ...]:
    """The ids in TRDD-2V7OAUPE's frontmatter `blocked-by:`, or () when that field is absent or empty."""
    for folder in trdd_common.DESIGN_FOLDERS:
        for _scope, card in trdd_common.trdd_files(folder, str(root)):
            if trdd_common.extract_uid(card.name) != WIRING_CARD:
                continue
            # The same head read as parse_trdd_state, and the same blocked_by_ids trdd-drift's
            # hold uses: it keeps TRDD-shaped ids only, so a non-card blocker is not checked here.
            with card.open("r", encoding="utf-8", errors="replace") as f:
                head = f.read(trdd_common.HEAD_BYTES)
            fm = trdd_common.FRONTMATTER_RE.match(head)
            if fm is None:
                pytest.fail(f"TRDD-{WIRING_CARD} has no frontmatter block, so the gate cannot read its blocked-by")
            bm = trdd_common.FM_BLOCKED_BY_RE.search(fm.group(1))
            return tuple(trdd_common.blocked_by_ids(bm.group(1))) if bm else ()
    # Fail rather than return (): a renamed or deleted card would silently shrink the gate to BLOCKERS.
    pytest.fail(f"TRDD-{WIRING_CARD} is not on the board (renamed or deleted), so the gate cannot read its blocked-by")


def _gate_blockers(card_blockers: Iterable[str]) -> list[str]:
    """Every id the gate checks: BLOCKERS plus the ids TRDD-2V7OAUPE's blocked-by lists."""
    # Both lists count: BLOCKERS alone misses a blocker added to the card, and blocked-by alone lets the wiring through once someone empties it by hand.
    return sorted(set(BLOCKERS) | set(card_blockers))


def _other(blocker: str) -> str:
    return next(uid for uid in BLOCKERS if uid != blocker)


# trdd_common.trdd_files resolves the LOCAL design root through _main_checkout_root, which runs
# `git worktree list --porcelain`: read-only, but the sandbox classes the `worktree` verb as
# mutating. The test itself spawns nothing. Every real-board test carries the marker because
# _main_checkout_root is lru_cached: an unmarked one would pass only after a marked one ran.
@pytest.mark.real_subprocess("git")
def test_real_hooks_json_respects_the_wiring_gate() -> None:
    """The shipped hooks.json loads the mod only if every blocker of TRDD-2V7OAUPE has shipped."""
    hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    blockers = _gate_blockers(_card_blockers(_REPO))
    refusal = wiring_refusal(hooks, _repo_columns(_REPO), blockers)
    assert refusal is None, refusal


@pytest.mark.real_subprocess("git")  # same LOCAL-root git probe as the test above
def test_both_blocker_cards_exist() -> None:
    """Both blocker cards are on the board, so a refusal never points at a card nobody can find."""
    columns = _repo_columns(_REPO)
    missing = [uid for uid in BLOCKERS if uid not in columns]
    assert missing == [], f"blocker card(s) renamed or deleted: {missing} — the wiring gate would refuse forever without explanation"


@pytest.mark.real_subprocess("git")  # same LOCAL-root git probe as the tests above
def test_card_lists_the_gate_blockers_while_blocked() -> None:
    """While TRDD-2V7OAUPE is blocked, its blocked-by names every id in BLOCKERS, so the two lists cannot drift apart."""
    columns = _repo_columns(_REPO)
    if columns.get(WIRING_CARD) != "blocked":
        pytest.skip(f"TRDD-{WIRING_CARD} left blocked (column {columns.get(WIRING_CARD, '')!r}); drift's release empties blocked-by, so only BLOCKERS still applies")
    card_blockers = set(_card_blockers(_REPO))
    assert set(BLOCKERS) <= card_blockers, f"TRDD-{WIRING_CARD} is blocked but its blocked-by lacks {sorted(set(BLOCKERS) - card_blockers)}: add them to the card or drop them from BLOCKERS so the two lists agree"


@pytest.mark.parametrize("blocker", BLOCKERS)
@pytest.mark.parametrize("column", [*_NEVER_SHIPPED, None], ids=[*_NEVER_SHIPPED, "missing"])
def test_gate_refuses_modules_until_both_blockers_ship(blocker: str, column: str | None) -> None:
    """A blocker that has not shipped keeps the mod unwired, and the refusal names that blocker."""
    columns = {_other(blocker): "complete"}
    if column is not None:  # None = the blocker's card is not on the board at all
        columns[blocker] = column
    refusal = wiring_refusal({"hooks": {}, "modules": {}}, columns, BLOCKERS)
    assert refusal is not None
    assert f"TRDD-{blocker}" in refusal
    assert f"TRDD-{_other(blocker)}" not in refusal


@pytest.mark.parametrize("column", _SHIPPED)
def test_gate_allows_modules_once_both_ship(column: str) -> None:
    """Once both blockers sit in a shipped column, hooks.json may load the mod."""
    assert wiring_refusal({"hooks": {}, "modules": {}}, dict.fromkeys(BLOCKERS, column), BLOCKERS) is None


def test_gate_ignores_hooks_json_without_modules() -> None:
    """A hooks.json with no "modules" key loads no mod, so the blockers' columns do not matter."""
    assert wiring_refusal({"hooks": {}}, dict.fromkeys(BLOCKERS, "design"), BLOCKERS) is None


@pytest.mark.parametrize("column", _NEVER_SHIPPED)
def test_gate_allows_exactly_the_nudge_entry_while_blockers_are_open(column: str) -> None:
    """TRDD-GOLIQHY3: the nudge-only entry loads no shield code, so open blockers do not hold it."""
    assert wiring_refusal({"hooks": {}, "modules": ["./nudge/register.ts"]}, dict.fromkeys(BLOCKERS, column), BLOCKERS) is None


@pytest.mark.parametrize("column", _NEVER_SHIPPED)
def test_gate_allows_exactly_the_combined_entry_while_blockers_are_open(column: str) -> None:
    """TRDD-O6ZCSAK6: the combined entry loads no shield code either, so open blockers do not hold it."""
    assert wiring_refusal({"hooks": {}, "modules": ["./janitor-mods.ts"]}, dict.fromkeys(BLOCKERS, column), BLOCKERS) is None


@pytest.mark.parametrize(
    "modules",
    [
        ["./nudge/register.ts", "./secret-shield/register.ts"],
        ["./secret-shield/register.ts", "./nudge/register.ts"],
        ["./secret-shield/register.ts"],
        "./nudge/register.ts",
        ["nudge/register.ts"],
        ["./nudge/../secret-shield/register.ts"],
        ["./index.ts"],
        [],
        ["./janitor-mods.ts", "./secret-shield/register.ts"],
        ["./janitor-mods.ts", "./nudge/register.ts"],
        ["./nudge/register.ts", "./janitor-mods.ts"],
        "./janitor-mods.ts",
        ["janitor-mods.ts"],
        ["./janitor-mods"],
        ["./nudge/../janitor-mods.ts"],
        ["./harness-command/register.ts"],
        ["./nudge/register.ts", "./harness-command/register.ts"],
        ["./liveness/register.ts"],
        ["./janitor-agent/register.ts"],
    ],
    ids=[
        "nudge-plus-shield", "shield-plus-nudge", "shield", "string", "no-dot-slash", "dotdot", "index", "empty",
        "entry-plus-shield", "entry-plus-nudge", "nudge-plus-entry", "entry-string", "entry-no-dot-slash", "entry-no-suffix", "entry-dotdot",
        "harness-command-alone", "nudge-plus-harness-command", "liveness", "janitor-agent",
    ],
)
def test_gate_refuses_any_other_modules_value(modules: object) -> None:
    """Anything but one of the two exact lists still waits for the blockers."""
    assert wiring_refusal({"hooks": {}, "modules": modules}, dict.fromkeys(BLOCKERS, "design"), BLOCKERS) is not None


def test_gate_refuses_a_blocker_only_the_card_lists() -> None:
    """A blocker named only in the card's blocked-by keeps the mod unwired even with both BLOCKERS shipped."""
    columns = {**dict.fromkeys(BLOCKERS, "complete"), "ZZZZZZZZ": "design"}
    refusal = wiring_refusal({"hooks": {}, "modules": {}}, columns, _gate_blockers(("ZZZZZZZZ",)))
    assert refusal is not None
    assert "TRDD-ZZZZZZZZ" in refusal
    assert not any(f"TRDD-{uid}" in refusal for uid in BLOCKERS)


def test_gate_keeps_blockers_when_the_card_lists_none() -> None:
    """An emptied blocked-by does not open the gate, because BLOCKERS still counts."""
    refusal = wiring_refusal({"hooks": {}, "modules": {}}, {}, _gate_blockers(()))
    assert refusal is not None
    assert all(f"TRDD-{uid}" in refusal for uid in BLOCKERS)


def test_plugin_json_declares_no_other_hooks_file() -> None:
    """plugin.json declares no hooks of its own, so hooks/hooks.json is the only hooks file to guard."""
    manifest = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    assert "hooks" not in manifest, "plugin.json now declares its own hooks, which could load the mod from a file this gate does not read; extend the gate to that file"


# ---------- The import closure of a modules entry (TRDD-GOLIQHY3, TRDD-O6ZCSAK6) ----------

# Every way a TS/JS module names another: `from "x"` (import and export), `import "x"`,
# `import("x")`, `require("x")`, the last two also with a template string. A look-alike in a comment or
# a string counts too: a false hit fails a test loudly, a missed import would let shield code load
# through an allowed entry.
_SPECIFIER_RE = re.compile(r"(?:\bfrom|\bimport|\bimport\s*\(|\brequire\s*\()\s*[\"\x27\x60]([^\"\x27\x60\n]+)[\"\x27\x60]")
# An import() or require() whose argument is not one whole literal: the file it loads is only known at
# run time ("./logic" + tail), so no closure can vouch for it.
_COMPUTED_IMPORT_RE = re.compile(r"\b(?:import|require)\s*\((?!\s*[\"\x27\x60][^\"\x27\x60\n]+[\"\x27\x60]\s*\))[^\n]{0,60}")
# Bare specifiers an allowed entry may name: the mods API types and its test kit, nothing else.
_ALLOWED_BARE = frozenset({"claude-code", "claude-code/testing"})
_MODULE_SUFFIXES = (".ts", ".tsx", ".mts", ".js", ".mjs")


def _resolve_relative(importer: Path, spec: str) -> Path | None:
    """The file a relative specifier names: as written, with each suffix, then as a folder index."""
    base = importer.parent / spec
    candidates = [base, *(base.parent / f"{base.name}{suffix}" for suffix in _MODULE_SUFFIXES), *(base / f"index{suffix}" for suffix in _MODULE_SUFFIXES)]
    return next((c.resolve() for c in candidates if c.is_file()), None)


def import_closure_violations(entry: Path, *allowed: Path) -> list[str]:
    """Every import reachable from `entry` that names hooks/secret-shield, leaves every folder or file
    of `allowed`, resolves to no file, is computed, or is a bare specifier outside _ALLOWED_BARE; []
    when the closure is clean."""
    roots = [path.resolve() for path in allowed]
    names = ", ".join(root.name if root.is_file() else f"{root.name}/" for root in roots)
    violations: list[str] = []
    seen: set[Path] = set()
    todo = [entry.resolve()]
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.add(current)
        source = current.read_text(encoding="utf-8")
        for call in _COMPUTED_IMPORT_RE.findall(source):
            violations.append(f"{current.name}: has a computed import {call!r}, so the file it loads cannot be checked")
        for spec in _SPECIFIER_RE.findall(source):
            where = f"{current.name}: {spec!r}"
            if "secret-shield" in spec:
                violations.append(f"{where} names the secret-shield mod")
            elif spec.startswith((".", "/")):
                target = _resolve_relative(current, spec)
                if target is None:
                    violations.append(f"{where} resolves to no file")
                elif not any(target.is_relative_to(root) for root in roots):
                    violations.append(f"{where} leaves {names}")
                else:
                    todo.append(target)
            elif spec not in _ALLOWED_BARE:
                violations.append(f"{where} is a bare import outside {sorted(_ALLOWED_BARE)}")
    return violations


def test_nudge_import_closure_stays_inside_hooks_nudge() -> None:
    """What a modules entry of ./nudge/register.ts loads (register.ts and every file it imports)
    stays inside hooks/nudge and never names hooks/secret-shield, so that entry cannot load the shield."""
    assert NUDGE_ENTRY.is_file(), f"{NUDGE_ENTRY} is gone: a nudge-only modules entry would load nothing"
    assert import_closure_violations(NUDGE_ENTRY, NUDGE_DIR) == []


def test_no_nudge_file_imports_the_secret_shield() -> None:
    """No module file under hooks/nudge, its tests included, imports from outside hooks/nudge or names
    hooks/secret-shield, so an import added to any of them is caught, not only one on the closure."""
    files = sorted(p for suffix in _MODULE_SUFFIXES for p in NUDGE_DIR.rglob(f"*{suffix}"))
    assert files, f"no module files under {NUDGE_DIR}"
    assert [v for f in files for v in import_closure_violations(f, NUDGE_DIR)] == []


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("import { redact } from \"../secret-shield/patterns\"", "names the secret-shield mod"),
        ("export * from \"../liveness/register\"", "leaves nudge/"),
        ("const m = await import(\"./missing\")", "resolves to no file"),
        ("import fs from \"node:fs\"", "is a bare import outside"),
        ("const s = require(\"../secret-shield\")", "names the secret-shield mod"),
        ("import \"./logic\"", "names the secret-shield mod"),
    ],
    ids=["shield-import", "sibling-mod", "missing-file", "bare-node", "require-shield", "transitive"],
)
def test_closure_check_flags_each_escape(tmp_path: Path, line: str, expected: str) -> None:
    """The closure check is not vacuous: each way out of hooks/nudge, direct or through a file the
    entry imports, is reported."""
    hooks = tmp_path / "hooks"
    nudge = hooks / "nudge"
    nudge.mkdir(parents=True)
    (hooks / "liveness").mkdir()
    (hooks / "liveness" / "register.ts").write_text("export const register = 1\n", encoding="utf-8")
    (nudge / "logic.ts").write_text("export { x } from \"../secret-shield/cards\"\n", encoding="utf-8")
    (nudge / "register.ts").write_text(f"import type {{ Register }} from \"claude-code\"\n{line}\n", encoding="utf-8")
    violations = import_closure_violations(nudge / "register.ts", nudge)
    assert any(expected in v for v in violations), violations


def test_closure_check_passes_a_clean_mod(tmp_path: Path) -> None:
    """A mod that imports only its own files and the mods API types has no violation."""
    nudge = tmp_path / "nudge"
    nudge.mkdir()
    (nudge / "logic.ts").write_text("export const x = 1\n", encoding="utf-8")
    (nudge / "register.ts").write_text("import type { Register } from \"claude-code\"\nimport { x } from \"./logic\"\n", encoding="utf-8")
    assert import_closure_violations(nudge / "register.ts", nudge) == []

# ---------- The combined entry: nudge plus harness-command (TRDD-O6ZCSAK6) ----------


def test_combined_entry_import_closure_reaches_only_its_two_mods() -> None:
    """What a modules entry of ./janitor-mods.ts loads is that file and files of hooks/nudge and
    hooks/harness-command, so that entry cannot load the shield, liveness or janitor-agent."""
    assert MODS_ENTRY.is_file(), f"{MODS_ENTRY} is gone: a combined modules entry would load nothing"
    assert import_closure_violations(MODS_ENTRY, *MODS_ENTRY_ROOTS) == []


def test_combined_entry_imports_both_mods() -> None:
    """The entry names both register files, so the closure check above follows real imports."""
    specifiers = set(_SPECIFIER_RE.findall(MODS_ENTRY.read_text(encoding="utf-8")))
    assert {"./nudge/register", "./harness-command/register"} <= specifiers


def test_no_harness_command_file_leaves_its_folder() -> None:
    """No module file under hooks/harness-command, its tests included, imports from outside that folder:
    the same rule hooks/nudge has, so an import added to any of them is caught."""
    files = sorted(p for suffix in _MODULE_SUFFIXES for p in HARNESS_COMMAND_DIR.rglob(f"*{suffix}"))
    assert files, f"no module files under {HARNESS_COMMAND_DIR}"
    assert [v for f in files for v in import_closure_violations(f, HARNESS_COMMAND_DIR)] == []


def _combined_tree(root: Path) -> tuple[Path, tuple[Path, ...]]:
    """A hooks folder with the entry, its two mods and the three mods it may not reach; returns the
    entry and the roots its imports may stay in, the ones MODS_ENTRY_ROOTS names."""
    hooks = root / "hooks"
    for mod in ("nudge", "harness-command", "liveness", "janitor-agent", "secret-shield"):
        (hooks / mod).mkdir(parents=True)
        (hooks / mod / "logic.ts").write_text("export const x = 1\n", encoding="utf-8")
        (hooks / mod / "register.ts").write_text("import type { Register } from \"claude-code\"\nimport { x } from \"./logic\"\n", encoding="utf-8")
    # A file inside an allowed folder that is really a file of a mod the entry may not load.
    (hooks / "harness-command" / "linked.ts").symlink_to(hooks / "liveness" / "register.ts")
    entry = hooks / "janitor-mods.ts"
    entry.write_text("import { a } from \"./nudge/register\"\nimport { b } from \"./harness-command/register\"\n", encoding="utf-8")
    # From MODS_ENTRY_ROOTS, not a second list: a root added there makes the escape test of that mod fail.
    return entry, tuple(hooks / path.name for path in MODS_ENTRY_ROOTS)


def test_closure_check_passes_a_clean_combined_entry(tmp_path: Path) -> None:
    """The entry may import both mods, and they may import their own files, with no violation."""
    entry, roots = _combined_tree(tmp_path)
    assert import_closure_violations(entry, *roots) == []


_LEAVES_ENTRY = "leaves janitor-mods.ts, nudge/, harness-command/"


@pytest.mark.parametrize(
    ("importer", "line", "expected"),
    [
        ("janitor-mods.ts", "import { s } from \"./secret-shield/register\"", "names the secret-shield mod"),
        ("janitor-mods.ts", "import { l } from \"./liveness/register\"", _LEAVES_ENTRY),
        ("janitor-mods.ts", "export * from \"./janitor-agent/register\"", _LEAVES_ENTRY),
        ("janitor-mods.ts", "import \"./nudge/../liveness/logic\"", _LEAVES_ENTRY),
        ("janitor-mods.ts", "import \"./harness-command/linked\"", _LEAVES_ENTRY),
        ("janitor-mods.ts", "const m = await import(`./liveness/register`)", _LEAVES_ENTRY),
        ("janitor-mods.ts", "const m = await import(\"./nudge/logic\" + tail)", "has a computed import"),
        ("janitor-mods.ts", "const m = require(name)", "has a computed import"),
        ("janitor-mods.ts", "import fs from \"node:fs\"", "is a bare import outside"),
        ("janitor-mods.ts", "import { g } from \"./gone/register\"", "resolves to no file"),
        ("nudge/register.ts", "import { l } from \"../liveness/register\"", _LEAVES_ENTRY),
        ("harness-command/register.ts", "import { s } from \"../secret-shield/logic\"", "names the secret-shield mod"),
        ("harness-command/logic.ts", "import \"../janitor-agent/logic\"", _LEAVES_ENTRY),
    ],
    ids=["shield", "liveness", "janitor-agent", "dotdot", "symlink", "backtick", "computed-import", "computed-require", "bare-node", "missing-file", "through-nudge", "shield-through-harness", "two-hops"],
)
def test_combined_entry_closure_flags_each_escape(tmp_path: Path, importer: str, line: str, expected: str) -> None:
    """Each way out of the two folders is reported, from the entry itself or through a file it loads."""
    entry, roots = _combined_tree(tmp_path)
    source = entry.parent / importer
    source.write_text(f"{source.read_text(encoding='utf-8')}{line}\n", encoding="utf-8")
    violations = import_closure_violations(entry, *roots)
    assert [v for v in violations if expected in v and v.startswith(f"{source.name}: ")], violations
