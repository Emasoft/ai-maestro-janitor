#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""TRDD-F8EIVTSG increment 1: dry-run counts for the link-section redesign.

EVERY NUMBER THIS SCRIPT PRINTS IS AN ESTIMATE from a fourth boundary/link parser written in
Python before the Rust rule exists (WM-NOTE-08 already counts three copies). It is read-only on
every memory store: it never writes a page; `memgrep lint` is called with --no-fix --isolated.

BOUNDARIES USED
  (a),(b),(d) link-section spans: WM-NOTE-10 grammar, NOT a footer boundary. A link section is a
      heading whose text is exactly applies to / governed by / see also (ASCII case-insensitive,
      any level, outside fences) running to the next heading of any level (any line whose first
      non-whitespace char is '#', outside fences, as WM-NOTE-08) or EOF. No boundary is needed.
  (c) TRAILING boundary (WM-NOTE-08 copy 2, memory.rs:2545-2579): WMATOM-009 is defined on it
      (WM-LINT-11), so parity with `memgrep lint` requires it. The heading scan keeps the Rust
      behaviour of NOT skipping frontmatter; the atom scan skips frontmatter. The EARLIEST
      boundary (copy 1) is computed as a side column only.
"""
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

HOME = Path.home()
R = Path("<repo>")
SCOPES = {
    "LOCAL": HOME / ".claude/projects/DRIVE-Code-AI-MAESTRO-JANITOR-ai-maestro-janitor/memory",
    "PROJECT": R / ".claude/project/memory",
    # WM-SCOPE-07: the USER root is the janitor plugin DATA memory dir, hard-coded.
    "USER": HOME / ".claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory",
}
LINK_KINDS = {"applies to": "applies", "governed by": "governed", "see also": "see"}
RECIPROCAL = {"applies": "governed", "governed": "applies", "see": "see"}
EXCLUDED_SUBDIRS = {"user-mem", ".maint-staging"}  # memory.rs:26
MD_EXTS = {"md", "markdown", "mdown", "mkd", "mkdn", "mdx", "qmd", "mdwn"}
BOOTSTRAP_PREFIXES = ("(add component", "(radiates down", "(lateral links")  # SKILL.md:149-158 family
D12 = {"USER": "107 prose, 190 unbulleted, 2 footnote defs, 1 atom marker, 16 placeholder bullets, 1 multi-link",
       "PROJECT": "2 prose, 2 unbulleted, 1 atom marker, 16 placeholders"}
FOREIGN = ["atom_marker", "prose_block", "prose_bullet", "unbulleted_link_line", "footnote_def",
           "placeholder_bootstrap", "placeholder_other"]
FOREIGN_LINES = ["atom_marker", "atom_body", "prose_lines", "prose_bullet", "unbulleted_link_line", "footnote_def",
                 "footnote_cont", "placeholder_bootstrap", "placeholder_other"]

_LOWER = {c: c + 32 for c in range(65, 91)}


def ascii_lower(s):
    return s.translate(_LOWER)


def rust_lines(text):
    parts = text.split("\n")
    if parts and parts[-1] == "":
        parts.pop()
    return [p[:-1] if p.endswith("\r") else p for p in parts]


# ---- fences (memory.rs:4523-4600) ----
def fence_run(line):
    t = line.lstrip()
    if not t or t[0] not in "`~":
        return None
    ch = t[0]
    n = len(t) - len(t.lstrip(ch))
    if n < 3:
        return None
    return ch, n, t[n:]


def fence_step(line, st):
    """st is a one-item list holding None or (ch, len). True when the line is a delimiter."""
    fr = fence_run(line)
    if st[0] is not None:
        if fr and fr[0] == st[0][0] and fr[1] >= st[0][1] and fr[2].strip() == "":
            st[0] = None
            return True
        return False
    if fr:
        ch, n, info = fr
        if ch == "`" and "`" in info:
            return False
        st[0] = (ch, n)
        return True
    return False


def is_footer_text(low):
    h = low.lstrip().lstrip("#").strip()
    return h in LINK_KINDS or "notes and lessons learned" in low or "lessons learned" in low


def frontmatter_end(lines):
    if lines and lines[0].rstrip() == "---":
        j = 1
        while j < len(lines) and lines[j].rstrip() != "---":
            j += 1
        return min(j + 1, len(lines))
    return 0


def marker_line(line):
    """first_block_property_marker (memory.rs:1595): ^id [props] anchored, bracket-closed."""
    i = 0
    while i < len(line) and line[i] in " \t":
        i += 1
    if i >= len(line) or line[i] != "^":
        return False
    j = i + 1
    while j < len(line) and (line[j].isascii() and (line[j].isalnum() or line[j] in "-_")):
        j += 1
    if j == i + 1:
        return False
    k = j
    while k < len(line) and line[k] == " ":
        k += 1
    if k >= len(line) or line[k] != "[":
        return False
    depth = 0
    for m in range(k, len(line)):
        if line[m] == "[":
            depth += 1
        elif line[m] == "]":
            depth -= 1
            if depth == 0:
                return True
    return False


def headings_lint(lines):
    """[(0-based idx, is_footer)] for headings outside fences, whole text (frontmatter included)."""
    st = [None]
    out = []
    for i, line in enumerate(lines):
        if fence_step(line, st) or st[0] is not None:
            continue
        t = line.lstrip()
        if t.startswith("#"):
            out.append((i, is_footer_text(ascii_lower(t))))
    return out


def trailing_start(heads):
    if not heads or not heads[-1][1]:
        return None
    s = len(heads) - 1
    while s > 0 and heads[s - 1][1]:
        s -= 1
    return heads[s][0]


def earliest_start(heads):
    for i, f in heads:
        if f:
            return i
    return None


def atoms_lint(lines):
    """1-based marker lines (atoms_for_lint, memory.rs:5650)."""
    st = [None]
    out = []
    for i in range(frontmatter_end(lines), len(lines)):
        line = lines[i]
        if fence_step(line, st):
            continue
        if st[0] is None and line.lstrip().startswith("#"):
            continue
        if st[0] is None and marker_line(line):
            out.append(i + 1)
    return out


# ---- links ----
CODE_SPAN = re.compile(r"(`+).+?\1")
WIKI = re.compile(r"\[\[([^\[\]|]+?)(?:\|[^\[\]]*)?\]\]")
FN_DEF = re.compile(r"^\s*\[\^[^\]\s]+\]:")
BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")


def wikilinks(text):
    out = []
    for m in WIKI.finditer(CODE_SPAN.sub(" ", text)):
        u = m.group(1).split("#")[0].strip()
        if u:
            out.append(u)
    return out


def fm_fields(lines):
    end = frontmatter_end(lines)
    name = tier = None
    has_desc = False
    for l in lines[1:max(end - 1, 1)] if end else []:
        m = re.match(r"^name:\s*(.+?)\s*$", l)
        if m:
            name = m.group(1).strip("\"'")
        m = re.match(r"^\s+tier:\s*(\S+)", l)
        if m:
            tier = m.group(1)
        if l.startswith("description:"):
            has_desc = True
    return name, tier, has_desc, end


def classify_sections(lines, body_start):
    """Return sections: [{'kind','heading_line','rows':[(idx, text, cls, links, grammar)]}]."""
    secs, cur = [], None
    st = [None]
    state = dict(atom=False, bullet=False, bullet_gram=False, fn=False, prose=False)
    for i in range(body_start, len(lines)):
        line = lines[i]
        delim = fence_step(line, st)
        fenced = delim or st[0] is not None
        t = line.lstrip()
        if not fenced and t.startswith("#"):
            h = ascii_lower(t).lstrip("#").strip()
            if h in LINK_KINDS:
                cur = {"kind": LINK_KINDS[h], "line": i + 1, "rows": []}
                secs.append(cur)
            else:
                cur = None
            state.update(atom=False, bullet=False, bullet_gram=False, fn=False, prose=False)
            continue
        if cur is None:
            continue
        s = line.strip()
        links = wikilinks(line)
        rows = cur["rows"]
        indented = line[:1] in (" ", "\t")
        if s == "":
            state["fn"] = False
            state["prose"] = False
            continue
        if fenced:
            if state["atom"]:
                rows.append((i + 1, "atom_body", [], False))
            else:
                rows.append((i + 1, "prose_line" if state["prose"] else "prose_block_start", [], False))
                state["prose"] = True
            continue
        if FN_DEF.match(line):
            rows.append((i + 1, "footnote_def", links, False))
            state.update(atom=False, bullet=False, fn=True, prose=False)
            continue
        if marker_line(line):
            rows.append((i + 1, "atom_marker", links, False))
            state.update(atom=True, bullet=False, fn=False, prose=False)
            continue
        if state["fn"] and indented:
            rows.append((i + 1, "footnote_cont", links, False))
            continue
        state["fn"] = False
        if state["atom"]:
            rows.append((i + 1, "atom_body", links, False))
            continue
        m = BULLET.match(line)
        if m:
            text = m.group(2).strip()
            state["prose"] = False
            if links:
                rows.append((i + 1, "bullet_multi" if len(set(links)) >= 2 else "bullet", links, True))
                state.update(bullet=True, bullet_gram=True)
            elif indented and state["bullet"]:
                rows.append((i + 1, "continuation", [], state["bullet_gram"]))
            else:
                low = ascii_lower(text)
                if low == "(none yet)":
                    cls = "placeholder_legal"
                elif low.startswith(BOOTSTRAP_PREFIXES):
                    cls = "placeholder_bootstrap"
                elif low.startswith("("):
                    cls = "placeholder_other"
                else:
                    cls = "prose_bullet"
                rows.append((i + 1, cls + ("|" + text[:70] if cls.startswith("placeholder") or cls == "prose_bullet" else ""), [], False))
                state.update(bullet=True, bullet_gram=False)
            continue
        if indented and state["bullet"]:
            rows.append((i + 1, "continuation", links, state["bullet_gram"]))
            continue
        state["bullet"] = False
        if links:
            rows.append((i + 1, "unbulleted_link_line", links, False))
            state["prose"] = False
        else:
            rows.append((i + 1, "prose_block_start" if not state["prose"] else "prose_line", [], False))
            state["prose"] = True
    return secs


def collect_pages(root):
    out = []
    for dp, dns, fns in os.walk(root, followlinks=False):
        dns[:] = sorted(d for d in dns if not d.startswith(".") and d not in EXCLUDED_SUBDIRS)
        for fn in sorted(fns):
            p = Path(dp) / fn
            if fn.startswith(".") or fn.rsplit(".", 1)[-1].lower() not in MD_EXTS:
                continue
            low = fn.lower()
            if low in ("memory.md", "memory-index.md") or low.endswith("-proposed.md"):
                continue
            out.append(p)
    return sorted(out)


def load_scope(scope, root):
    pages = {}
    for p in collect_pages(root):
        is_link = p.is_symlink()
        if is_link and not p.exists():
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        lines = rust_lines(text)
        name, tier, has_desc, fm_end = fm_fields(lines)
        heads = headings_lint(lines)
        pg = dict(path=p, stem=p.stem, is_link=is_link, name=name, tier=tier,
                  curated=bool(name) and fm_end > 0, lines=lines, fm_end=fm_end,
                  atoms=atoms_lint(lines), trailing=trailing_start(heads), earliest=earliest_start(heads))
        pg["secs"] = classify_sections(lines, fm_end)
        pg["all_links"] = body_links(lines, fm_end)
        pg["fn_see"] = fn_under_see_also(lines, fm_end)
        pages[str(p)] = pg
    return pages


def body_links(lines, start):
    """Section-blind wikilinks of the body (what today's lint treats as edges), fence-aware."""
    st = [None]
    out = []
    for i in range(start, len(lines)):
        if fence_step(lines[i], st) or st[0] is not None:
            continue
        out.extend(wikilinks(lines[i]))
    return out


def fn_under_see_also(lines, start):
    """WM-NOTE-06 today (memory.rs:845-880): footnote def whose NEAREST preceding '#' line
    contains 'see also' (substring, no fence awareness). Also returns the strict variant."""
    st = [None]
    contains = strict = 0
    for i in range(start, len(lines)):
        if fence_step(lines[i], st) or st[0] is not None:
            continue
        if FN_DEF.match(lines[i]):
            for j in range(i - 1, -1, -1):
                t = lines[j].lstrip()
                if t.startswith("#"):
                    h = ascii_lower(t).lstrip("#").strip()
                    if "see also" in h:
                        contains += 1
                    if h == "see also":
                        strict += 1
                    break
    return contains, strict


def build_keymap(pages):
    keys = {}
    for k in sorted(pages):
        pg = pages[k]
        stem = ascii_lower(pg["stem"])
        for key in (stem, stem.replace("_", "-"), pg["name"]):
            if key:
                keys.setdefault(key, k)
    return keys


def resolve(url, pg, keys, pages):
    if "://" in url or url.startswith("mailto:"):
        return None, "external"
    if "/" in url or url.endswith(".md"):
        t = os.path.realpath(pg["path"].parent / url)
        for k, o in pages.items():
            if os.path.realpath(k) == t:
                return k, "ok"
        return None, "unresolved"
    k = keys.get(ascii_lower(url.removesuffix(".md")))
    return (k, "ok") if k else (None, "unresolved")


# ---- lint ----
def run_lint(root):
    r = subprocess.run(["memgrep", "lint", str(root), "--no-fix", "--isolated", "--output-format", "json",
                        "--exit-zero"], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"memgrep lint failed rc={r.returncode} for {root}: {r.stderr.strip()}")
    return json.loads(r.stdout)


def top(rows, n=5):
    return sorted(rows, key=lambda r: (-r[0], r[1]))[:n]


def analyse(scope, root):
    pages = load_scope(scope, root)
    keys = build_keymap(pages)
    real = {k: p for k, p in pages.items() if not p["is_link"]}
    cur = {k: p for k, p in real.items() if p["curated"]}
    res = dict(scope=scope, root=str(root), walked=len(pages), symlinks=sum(p["is_link"] for p in pages.values()),
               real=len(real), curated=len(cur), noncurated=sorted(p["stem"] for p in real.values() if not p["curated"]))

    # (a)
    kp, kl = defaultdict(set), Counter()
    per_page = {}
    placeholders = Counter()
    fn_by_sec = Counter()
    multi_pages, multi_lines, dup_sec_pages = set(), 0, 0
    for k, p in cur.items():
        c = Counter()
        if any(v > 1 for v in Counter(s["kind"] for s in p["secs"]).values()):
            dup_sec_pages += 1
        for s in p["secs"]:
            for (ln, cls, links, gram) in s["rows"]:
                base, _, text = cls.partition("|")
                if base == "bullet_multi":
                    multi_pages.add(k)
                    multi_lines += 1
                elif base == "footnote_def":
                    fn_by_sec[s["kind"]] += 1
                    c[base] += 1
                elif base == "footnote_cont":
                    c["footnote_cont"] += 1
                elif base == "prose_block_start":
                    c["prose_block"] += 1
                    c["prose_lines"] += 1
                elif base == "prose_line":
                    c["prose_lines"] += 1
                elif base == "atom_body":
                    c["atom_body"] += 1
                elif base in ("atom_marker", "prose_bullet", "unbulleted_link_line",
                              "placeholder_bootstrap", "placeholder_other"):
                    c[base] += 1
                    if text:
                        placeholders[(base, text)] += 1
        per_page[k] = c
        for kind in FOREIGN:
            if c[kind]:
                kp[kind].add(k)
        for kind in FOREIGN_LINES:
            kl[kind] += c[kind]
    fires = {k for k, c in per_page.items() if any(c[x] for x in FOREIGN)}
    fires_nb = {k for k, c in per_page.items() if any(c[x] for x in FOREIGN if x != "placeholder_bootstrap")}
    res["a"] = dict(fires=len(fires), fires_nonbootstrap=len(fires_nb),
                    pages={kd: len(kp[kd]) for kd in FOREIGN}, lines={kd: kl[kd] for kd in FOREIGN_LINES},
                    prose_blocks=sum(c["prose_block"] for c in per_page.values()),
                    multi_pages=len(multi_pages), multi_lines=multi_lines,
                    fn_by_section=dict(fn_by_sec), dup_section_pages=dup_sec_pages, placeholders=placeholders,
                    worst=top([(sum(c[x] for x in FOREIGN_LINES), cur[k]["stem"],
                                {x: c[x] for x in FOREIGN_LINES if c[x]}) for k, c in per_page.items()
                               if any(c[x] for x in FOREIGN)], 5))

    # today's section-blind pairs (parity against WMLINK-002)
    directed = set()
    for k, p in real.items():
        for u in p["all_links"]:
            b, st = resolve(u, p, keys, pages)
            if st == "ok" and b != k and not pages[b]["is_link"]:
                directed.add((k, b))
    pairs = {frozenset((a, b)) for a, b in directed if (b, a) not in directed}
    res["blind_pairs"] = pairs

    # (b): edges per variant. fixer = every [[target]] in a link section except footnote-def lines
    # (D5: footnote defs move to the Notes pool); all = pre-fixer (section-wide); grammar = bullets only.
    def edges(variant):
        e = defaultdict(set)  # (A, type) -> raw targets
        for k, p in cur.items():
            for s in p["secs"]:
                for (ln, cls, links, gram) in s["rows"]:
                    base = cls.split("|")[0]
                    if not links:
                        continue
                    if variant == "grammar" and not gram:
                        continue
                    if variant == "fixer" and base in ("footnote_def", "footnote_cont"):
                        continue
                    e[(k, s["kind"])].update(links)
        return e

    out_b = {}
    for variant in ("all", "fixer", "grammar"):
        resolved, cross, unres, selfl = set(), 0, 0, 0
        for (a, t), tg in edges(variant).items():
            for u in tg:
                b, st = resolve(u, pages[a], keys, pages)
                if st != "ok":
                    unres += 1
                elif pages[b]["is_link"]:
                    cross += 1  # symlink = PROJECT page published into USER: cross-scope (WM-WIKI-04a)
                elif b == a:
                    selfl += 1
                else:
                    resolved.add((a, t, b))
        have = defaultdict(set)
        for a, t, b in resolved:
            have[(a, t)].add(b)
        one = [(a, t, b) for a, t, b in resolved if a not in have[(b, RECIPROCAL[t])]]
        wrong = [x for x in one if any(x[0] in have[(x[2], t2)] for t2 in RECIPROCAL if t2 != RECIPROCAL[x[1]])]
        by_src = Counter(pages[a]["stem"] for a, _, _ in one)
        blind_rec = sum(1 for a, _, b in one if (b, a) in directed)
        out_b[variant] = dict(edges=len(resolved), one_sided=len(one), wrong_type=len(wrong),
                              pages=len(by_src), blind_rec=blind_rec, cross_scope_symlink=cross, unresolved=unres, self=selfl,
                              worst=top([(n, s) for s, n in by_src.items()], 5))
    res["b"] = out_b
    # tier shape
    shape = []
    for k, p in cur.items():
        kinds = {s["kind"] for s in p["secs"]}
        if p["tier"] in ("hub", "aspect") and "governed" in kinds and "applies" not in kinds:
            shape.append((p["stem"], "hub/aspect has Governed by without Applies to"))
        if p["tier"] == "component" and "applies" in kinds:
            shape.append((p["stem"], "component has Applies to"))
    res["b_tier"] = dict(shape=shape, no_tier=sum(1 for p in cur.values() if not p["tier"]),
                         tiers=dict(Counter(p["tier"] for p in cur.values())))
    # (c)
    lint = run_lint(root)
    lint_atom = {(f["path"], f["line"]) for f in lint if f["code"] == "WMATOM-009"}
    mine = {}
    mine_early = {}
    for k, p in cur.items():
        if p["trailing"] is not None:
            hit = [ln for ln in p["atoms"] if ln > p["trailing"]]
            if hit:
                mine[k] = hit
        if p["earliest"] is not None:
            hit = [ln for ln in p["atoms"] if ln > p["earliest"]]
            if hit:
                mine_early[k] = hit
    mine_set = {(k, ln) for k, v in mine.items() for ln in v}
    lint_pages = {pth for pth, _ in lint_atom}
    res["c"] = dict(mine_pages=len(mine), mine_atoms=len(mine_set), lint_pages=len(lint_pages),
                    lint_atoms=len(lint_atom), only_mine_pages=sorted(set(mine) - lint_pages),
                    only_lint_pages=sorted(lint_pages - set(mine)), only_mine_atoms=sorted(mine_set - lint_atom),
                    only_lint_atoms=sorted(lint_atom - mine_set), disagree_pages=len(set(mine) ^ lint_pages),
                    early_pages=len(mine_early), early_atoms=sum(len(v) for v in mine_early.values()),
                    lint_total=len(lint), lint_codes=dict(Counter(f["code"] for f in lint)))
    lp = {}
    for f in lint:
        if f["code"] == "WMLINK-002":
            a, _, b = f["anchor"][len("link:"):].partition("::")
            lp[frozenset((Path(a).stem, Path(b).stem))] = f["path"]
    mp = {frozenset(pages[x]["stem"] for x in pr) for pr in pairs}
    res["wmlink"] = dict(lint=len(lp), mine=len(mp), only_mine=sorted(tuple(sorted(x)) for x in mp - set(lp)),
                         only_lint=sorted(tuple(sorted(x)) for x in set(lp) - mp))
    # (d)
    cs = [(p["fn_see"][0], p["fn_see"][1]) for p in cur.values()]
    res["d"] = dict(pages_contains=sum(1 for a, _ in cs if a), defs_contains=sum(a for a, _ in cs),
                    pages_strict=sum(1 for _, b in cs if b), defs_strict=sum(b for _, b in cs))
    return res, pages


def fmt(results):
    L = []
    w = L.append
    w("# F8EIVTSG increment 1 dry-run counts (ESTIMATE)")
    w("")
    w("All numbers are ESTIMATES from a fourth boundary/link parser (Python, written before the Rust rule exists).")
    w("Boundary: (a)(b)(d) use WM-NOTE-10 link-section spans (exact heading, any level, outside fences, to the next")
    w("heading or EOF), no footer boundary. (c) uses the TRAILING boundary (WM-NOTE-08 copy 2) because WMATOM-009 is")
    w("defined on it; the EARLIEST boundary (copy 1) is a side column.")
    w("")
    w("| scope | root | walked | symlinks (skipped as pages) | curated | non-curated |")
    w("|---|---|---|---|---|---|")
    for r in results:
        w(f"| {r['scope']} | {r['root']} | {r['walked']} | {r['symlinks']} | {r['curated']} | {len(r['noncurated'])} {r['noncurated'][:6]} |")
    for r in results:
        a = r["a"]
        w("")
        w(f"## {r['scope']} (a) WM-LINT-12 would fire")
        w(f"pages firing (any foreign kind): {a['fires']} of {r['curated']}; excluding bootstrap-only placeholders: {a['fires_nonbootstrap']}")
        w("| kind | pages | lines |")
        w("|---|---|---|")
        for kd in FOREIGN_LINES:
            pg = a["pages"].get(kd, "-")
            extra = f" ({a['prose_blocks']} blocks)" if kd == "prose_lines" else ""
            w(f"| {kd}{extra} | {pg if kd != 'prose_lines' else a['pages']['prose_block']} | {a['lines'][kd]} |")
        w(f"| multi_link_bullet (LEGAL per WM-NOTE-10, not firing) | {a['multi_pages']} | {a['multi_lines']} |")
        w("(atom_body and footnote_cont are the body lines of an atom / footnote def, shown for line reconciliation, not separate kinds)")
        w(f"footnote defs by link-section: {a['fn_by_section']}; pages with a duplicated link-section heading: {a['dup_section_pages']}")
        ph = {k: v for k, v in a["placeholders"].items() if k[0].startswith("placeholder")}
        pb = {k: v for k, v in a["placeholders"].items() if k[0] == "prose_bullet"}
        if ph:
            w("placeholder texts: " + "; ".join(f"{k[0]} x{v} `{k[1]}`" for k, v in sorted(ph.items(), key=lambda x: -x[1])[:12]))
        if pb:
            w("linkless-bullet samples (first 8 of %d distinct): " % len(pb) + "; ".join(f"`{k[1]}`" for k in sorted(pb)[:8]))
        d12 = D12.get(r["scope"])
        if d12:
            w(f"D12 figures (TRDD, line counts) for {r['scope']}: {d12}; mine: prose {a['lines']['prose_lines']}, unbulleted {a['lines']['unbulleted_link_line']}, footnote defs {a['lines']['footnote_def']}, atom markers {a['lines']['atom_marker']}, placeholders(bootstrap+other) {a['lines']['placeholder_bootstrap'] + a['lines']['placeholder_other']}, linkless bullets {a['lines']['prose_bullet']}, multi-link {a['multi_lines']}")
        w("5 worst pages by foreign lines (count, page, breakdown): " + " | ".join(f"{n} {s} {d}" for n, s, d in a["worst"]))
        b = r["b"]
        w("")
        w(f"## {r['scope']} (b) WM-WIKI-07 one-sided typed edges (same scope only)")
        w("| edge set | edges evaluated | one-sided | of which B links back to A somewhere (section-blind reciprocal) | of which wrong-type reciprocal | pages with >=1 | cross-scope (symlink) skipped | unresolved in scope skipped |")
        w("|---|---|---|---|---|---|---|---|")
        for v, label in (("all", "pre-fixer (all [[ in link sections)"), ("fixer", "post-fixer (minus footnote defs)"), ("grammar", "grammar bullets only")):
            x = b[v]
            w(f"| {label} | {x['edges']} | {x['one_sided']} | {x['blind_rec']} | {x['wrong_type']} | {x['pages']} | {x['cross_scope_symlink']} | {x['unresolved']} |")
        w("5 worst source pages (post-fixer one-sided edges): " + " | ".join(f"{n} {s}" for n, s in b["fixer"]["worst"]))
        t = r["b_tier"]
        w(f"tier shape violations: {len(t['shape'])} {t['shape'][:6]}; pages without tier: {t['no_tier']}; tiers: {t['tiers']}")
        wl = r["wmlink"]
        w(f"parity of my section-blind pair count vs lint WMLINK-002: mine {wl['mine']} / lint {wl['lint']}; only-mine {wl['only_mine']}; only-lint {wl['only_lint']}")
        c = r["c"]
        w("")
        w(f"## {r['scope']} (c) WMATOM-009 parity (trailing boundary)")
        w(f"mine: {c['mine_pages']} pages / {c['mine_atoms']} atoms; lint: {c['lint_pages']} pages / {c['lint_atoms']} atoms; "
          f"DISAGREEMENT (page symmetric difference): {c['disagree_pages']}; earliest-boundary side column: {c['early_pages']} pages / {c['early_atoms']} atoms")
        w(f"only-mine atoms (page:line): {[(Path(p).name, l) for p, l in c['only_mine_atoms']]}")
        w(f"only-lint atoms: {[(Path(p).name, l) for p, l in c['only_lint_atoms']]}; lint total findings {c['lint_total']} {c['lint_codes']}")
        d = r["d"]
        w("")
        w(f"## {r['scope']} (d) See-also footnote pool (WM-NOTE-06)")
        w(f"today's rule (nearest preceding heading CONTAINS 'see also'): {d['pages_contains']} pages / {d['defs_contains']} defs; strict (heading exactly See also): {d['pages_strict']} pages / {d['defs_strict']} defs")
    return "\n".join(L)


def main():
    for name, root in SCOPES.items():
        if not root.is_dir():
            sys.exit(f"FATAL: {name} memory dir missing: {root}")
        print(f"{name}: {root}", file=sys.stderr)
    results = []
    for name, root in SCOPES.items():
        r, pages = analyse(name, root)
        r["_stem"] = {k: p["stem"] for k, p in pages.items()}
        results.append(r)
    print(fmt(results))


if __name__ == "__main__":
    main()
