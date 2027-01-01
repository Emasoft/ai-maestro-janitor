#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""TRDD-QAF3N673 increment 3: per-class counts of the proposed link-section grammar.

EVERY NUMBER IS AN ESTIMATE from a Python parser. Read-only on every memory store. The link-section
boundary and bullet parsing are NOT re-invented: they are imported from the F8EIVTSG replica
(scripts_dev/f8eivtsg-dryrun/count_link_sections.py: load_scope / classify_sections).

usage: grammar_counts.py            -> markdown report body on stdout
       grammar_counts.py --sample STORE  -> TSV (class, path, line): 5 evenly spaced rows per class
"""
import re
import sys
from collections import Counter

sys.dont_write_bytecode = True  # do not drop a __pycache__ in the replica directory
sys.path.insert(0, "<repo>/scripts_dev/f8eivtsg-dryrun")
import count_link_sections as c  # noqa: E402

SCOPE_RE = re.compile(r"(LOCAL|USER|PROJECT)[- ]scope")
INNER_WIKI = re.compile(r"\[\[([^\[\]|]+?)(?:\|[^\[\]]*)?\]\]")
TRDD_ID = re.compile(r"TRDD-[0-9A-Z]{8}")
PATHLIKE_FIRST = re.compile(r"^`[^`]*[/.][^`]*`")
CLASSES = ["A", "B", "C", "D", "E", "F", "P", "Pother", "U", "LEGAL", "NONE", "NB-atom", "NB-para", "NB-para-cont", "CMT", "NB-fn"]
DESC = {
    "A": "code-spanned [[x]] / `x.md` / `stem`, x is a same-store page, no raw [[x]]",
    "B": "code-spanned [[x]], x NOT a same-store page",
    "C": "(LOCAL|USER|PROJECT)[ -]scope prose, no same-store page ref",
    "D": "file or glob ref bullet (starts with backticked path-like span)",
    "E": "TRDD-<id8> ref bullet (starts with TRDD-)",
    "F": "other edge-less prose bullet",
    "P": "bootstrap placeholder ((add component / (radiates down / (lateral links)",
    "Pother": "other '(' placeholder (not in the draft table)",
    "U": "unbulleted line with a raw [[x]]",
    "LEGAL": "legal edge bullet (raw [[x]] in the bullet block)",
    "NONE": "- (none yet)",
    "NB-atom": "non-bullet foreign: atom marker",
    "NB-para": "non-bullet foreign: paragraph / fenced block start",
    "NB-fn": "non-bullet foreign: footnote definition",
    "NB-para-cont": "wrapped remainder of a U / NB-para line (not a new paragraph)",
    "CMT": "U / paragraph line inside an HTML comment (not a link line)",
}
DRAFT_PROJECT = {"A": 9, "B": 4, "C": 6, "D": 6, "E": 2, "F": 1, "P": 1}


def known(name, keys):
    return c.ascii_lower(name.split("#")[0].strip().removesuffix(".md")) in keys


def code_spans(text):
    return [m.group(0)[len(m.group(1)):-len(m.group(1))].strip() for m in c.CODE_SPAN.finditer(text)]


def classify_prose(block, keys):
    """Class of a bullet whose block has NO raw [[x]] (caller checks). Returns (class, targets)."""
    m = c.BULLET.match(block[0])
    btxt = m.group(2).strip()
    text = " ".join(l.strip() for l in block)
    wl_known, wl_unknown, md_known, stem_known = [], [], [], []
    for sp in code_spans(text):
        # the bare word [[wikilink]] in a code span is prose about the syntax, not a link target
        ws = [w.group(1).split("#")[0].strip() for w in INNER_WIKI.finditer(sp)]
        ws = [w for w in ws if w != "wikilink"]
        if ws:
            for w in ws:
                (wl_known if known(w, keys) else wl_unknown).append(w)
            continue
        if "/" in sp:
            mm = re.search(r"(?:^|/)memory/([^/\s]+)\.md$", sp)
            if mm and known(mm.group(1), keys):
                md_known.append(mm.group(1))
            continue
        if sp.endswith(".md"):
            if known(sp[:-3], keys):
                md_known.append(sp[:-3])
        elif known(sp, keys):
            stem_known.append(sp)
    targets = ([("[[x]]", n) for n in wl_known] + [("x.md", n) for n in md_known] + [("stem", n) for n in stem_known])
    if targets:
        return "A", targets
    if wl_unknown:
        return "B", [("[[x]]", n) for n in wl_unknown]
    if "scope" not in btxt.lower():
        if btxt.startswith("TRDD-"):
            return "E", []
        if PATHLIKE_FIRST.match(btxt):
            return "D", []
    if SCOPE_RE.search(btxt):
        return "C", []
    return "F", []


def page_globs(lines, fm_end):
    fm = lines[1:max(fm_end - 1, 1)] if fm_end else []
    out = []
    for n, l in enumerate(fm):
        m = re.match(r"^\s*globs:\s*(.*)$", l)
        if not m:
            continue
        rest = m.group(1).strip()
        if rest.startswith("["):
            if "]" not in rest:
                sys.exit(f"FATAL: multi-line flow globs not handled: {l!r}")
            out += [x.strip().strip("\"'") for x in rest.strip("[]").split(",") if x.strip()]
        elif rest == "":
            for l2 in fm[n + 1:]:
                m2 = re.match(r"^\s*-\s+(.+?)\s*$", l2)
                if not m2:
                    break
                out.append(m2.group(1).strip("\"'"))
    return out


def norm(g):
    return g[2:] if g.startswith("./") else g


def collect(store, root):
    pages = c.load_scope(store, root)
    keys = c.build_keymap(pages)
    back = {}
    for k, pg in pages.items():
        s = set()
        for sec in pg["secs"]:
            for row in sec["rows"]:
                for u in row[2]:
                    b, st = c.resolve(u, pg, keys, pages)
                    if st == "ok":
                        s.add(pages[b]["stem"])
        back[k] = s
    rows, aux = [], Counter()
    for k, pg in sorted(pages.items(), key=lambda kv: kv[1]["stem"]):
        if pg["is_link"]:
            continue
        lines = pg["lines"]
        globs = None
        for sec in pg["secs"]:
            for (idx, cls, links, gram) in sec["rows"]:
                base, _, txt = cls.partition("|")
                if base in ("continuation", "atom_body", "footnote_cont", "prose_line"):
                    aux[base] += 1
                    continue
                block = [lines[idx - 1]]
                j = idx
                while j < len(lines) and lines[j].strip() != "" and lines[j][:1] in (" ", "\t"):
                    block.append(lines[j])
                    j += 1
                rec = dict(store=store, stem=pg["stem"], path=str(pg["path"]), line=idx, sec=sec["kind"],
                           text=lines[idx - 1].strip(), targets=[], extra="")
                if base in ("bullet", "bullet_multi"):
                    rec["cls"] = "LEGAL"
                elif base == "unbulleted_link_line":
                    rec["cls"] = "U"
                elif base == "atom_marker":
                    rec["cls"] = "NB-atom"
                elif base == "prose_block_start":
                    rec["cls"] = "NB-para"
                elif base == "footnote_def":
                    rec["cls"] = "NB-fn"
                elif base == "placeholder_legal":
                    rec["cls"] = "NONE"
                elif base == "placeholder_bootstrap":
                    rec["cls"] = "P"
                elif base == "placeholder_other":
                    rec["cls"] = "Pother"
                elif base == "prose_bullet":
                    if c.wikilinks("\n".join(block[1:])):
                        rec["cls"] = "LEGAL"
                        rec["extra"] = "wrap-link"
                    else:
                        rec["cls"], tg = classify_prose(block, keys)
                        for kind, n in (tg if rec["cls"] == "A" else []):
                            key = keys[c.ascii_lower(n.removesuffix(".md"))]
                            tpg = pages[key]
                            rec["targets"].append((kind, n, tpg["stem"], pg["stem"] in back[key],
                                                   tpg["is_link"], tpg["stem"] == pg["stem"]))
                        if rec["cls"] == "B":
                            rec["bnames"] = [n for _, n in tg]
                        if rec["cls"] == "F":
                            if TRDD_ID.search(rec["text"]):
                                rec["extra"] = "F-has-TRDD-id"
                            elif any(("/" in s or "." in s) for s in code_spans(rec["text"])):
                                rec["extra"] = "F-has-path-span"
                        if rec["cls"] == "C":
                            low = rec["text"].lower()
                            if any(re.search(r"(?<![\w-])" + re.escape(p["stem"].lower()) + r"(?![\w-])", low)
                                   for p in pages.values()):
                                rec["extra"] = "C-plain-stem-mention"
                        if rec["cls"] == "D":
                            if globs is None:
                                globs = page_globs(lines, pg["fm_end"])
                            first = code_spans(rec["text"].split(None, 1)[1])[0]
                            rec["globs"] = globs
                            rec["dup"] = norm(first) in {norm(g) for g in globs}
                            rec["first"] = first
                else:
                    sys.exit(f"FATAL: unmapped row class {cls!r} {pg['path']}:{idx}")
                if rec["cls"] == "LEGAL":
                    rec["legal_a"] = legal_extra_targets(block, keys, pages, back, pg)
                rows.append(rec)
    # Post-pass: a line inside an HTML comment is not a link line (CMT), and an unindented line that
    # directly follows a U / NB-para line is the wrapped remainder of that paragraph (NB-para-cont),
    # not a new paragraph. Without this the USER U and NB-para counts were inflated (spot-check).
    by_page = {}
    for r in rows:
        by_page.setdefault(r["path"], []).append(r)
    for path, rs in by_page.items():
        pg = next(p for p in pages.values() if str(p["path"]) == path)
        in_cmt, cmt_lines = False, set()
        for i in range(pg["fm_end"], len(pg["lines"])):
            ln = pg["lines"][i]
            if "<!--" in ln:
                in_cmt = True
            if in_cmt:
                cmt_lines.add(i + 1)
            if "-->" in ln:
                in_cmt = False
        prev = {}
        for r in sorted(rs, key=lambda x: x["line"]):
            if r["cls"] in ("U", "NB-para") and r["line"] in cmt_lines:
                r["cls"] = "CMT"
            elif r["cls"] == "NB-para" and prev.get(r["line"] - 1) in ("U", "NB-para", "NB-para-cont"):
                r["cls"] = "NB-para-cont"
            prev[r["line"]] = r["cls"]
    return dict(pages=pages, rows=rows, aux=aux)


def legal_extra_targets(block, keys, pages, back, pg):
    """Same-store x named in a code span of a LEGAL bullet block without a raw [[x]] in that block."""
    cl, tg = classify_prose(block, keys)
    if cl != "A":
        return []
    raw = {c.ascii_lower(u.removesuffix(".md")) for u in c.wikilinks("\n".join(block))}
    out = []
    for kind, n in tg:
        low = c.ascii_lower(n.removesuffix(".md"))
        if low in raw:
            continue
        key = keys[low]
        tpg = pages[key]
        out.append((kind, n, tpg["stem"], pg["stem"] in back[key], tpg["is_link"], tpg["stem"] == pg["stem"]))
    return out
def clip(t, n=90):
    return t[:n].replace("|", "\\|")


def main():
    stores = {}
    for name, root in c.SCOPES.items():
        if not root.is_dir():
            sys.exit(f"FATAL: {name} dir missing: {root}")
        stores[name] = collect(name, root)
    if len(sys.argv) == 3 and sys.argv[1] == "--sample":
        rows = stores[sys.argv[2]]["rows"]
        for cl in CLASSES:
            rs = [r for r in rows if r["cls"] == cl]
            if not rs:
                continue
            pick = sorted({round(i * (len(rs) - 1) / 4) for i in range(5)}) if len(rs) > 5 else range(len(rs))
            for i in pick:
                print(f"{cl}\t{rs[i]['path']}\t{rs[i]['line']}")
        return
    L = []
    w = L.append
    w("# QAF3N673 grammar counts (ESTIMATE)")
    w("")
    w("All numbers are ESTIMATES from a Python parser (scripts_dev/qaf3n673-grammar/grammar_counts.py) reusing the F8EIVTSG replica's link-section boundary (heading exactly applies to / governed by / see also, any level, outside fences, to next heading) and bullet parsing. Sources = non-symlink pages; symlinked pages count only as present targets. One count = one row (bullet block / line) inside a link section.")
    w("")
    w("| store | non-symlink pages | symlinks | rows classed |")
    w("|---|---|---|---|")
    for s, d in stores.items():
        pg = d["pages"]
        w(f"| {s} | {sum(1 for p in pg.values() if not p['is_link'])} | {sum(1 for p in pg.values() if p['is_link'])} | {len(d['rows'])} |")
    w("")
    w("## Counts per class per store (ESTIMATE)")
    w("")
    w("| class | meaning | LOCAL | PROJECT | USER | draft PROJECT |")
    w("|---|---|---|---|---|---|")
    cnt = {s: Counter(r["cls"] for r in d["rows"]) for s, d in stores.items()}
    for cl in CLASSES:
        w(f"| {cl} | {DESC[cl]} | {cnt['LOCAL'][cl]} | {cnt['PROJECT'][cl]} | {cnt['USER'][cl]} | {DRAFT_PROJECT.get(cl, '-')} |")
    w("")
    w("Aux lines inside link sections, not separate classes: " + "; ".join(
        f"{s}: " + ", ".join(f"{k} {v}" for k, v in sorted(d["aux"].items())) for s, d in stores.items()))
    w("")
    w("Sub-counts (ESTIMATE): " + "; ".join(
        f"{s}: LEGAL wrap-link-only {sum(1 for r in d['rows'] if r['extra']=='wrap-link')}, "
        f"C with plain same-store stem mention {sum(1 for r in d['rows'] if r['extra']=='C-plain-stem-mention')}, "
        f"F with TRDD id {sum(1 for r in d['rows'] if r['extra']=='F-has-TRDD-id')}, "
        f"F with path-like span {sum(1 for r in d['rows'] if r['extra']=='F-has-path-span')}"
        for s, d in stores.items()))
    w("")
    w("## Class A rows (page, line, section, target[kind], link-back)")
    w("")
    for s, d in stores.items():
        ar = [r for r in d["rows"] if r["cls"] == "A"]
        tg = [(r, t) for r in ar for t in r["targets"]]
        mutual = sum(1 for _, t in tg if t[3])
        w(f"### {s}: {len(ar)} A bullets, {len(tg)} (bullet,target) pairs: {mutual} mutual, {len(tg) - mutual} one-sided; by kind {dict(Counter(t[0] for _, t in tg))}; targets that are symlinked pages {sum(1 for _, t in tg if t[4])}; self-refs {sum(1 for _, t in tg if t[5])}")
        if tg:
            w("")
            w("| page | line | section | target | kind | target links back raw | bullet (clipped) |")
            w("|---|---|---|---|---|---|---|")
            for r, t in tg:
                w(f"| {r['stem']} | L{r['line']} | {r['sec']} | {t[2]} | {t[0]} | {'mutual' if t[3] else 'ONE-SIDED'}{' (self)' if t[5] else ''} | {clip(r['text'])} |")
        w("")
    w("## Class D: duplicates of frontmatter globs: (ESTIMATE; exact string match of the bullet's first backticked span, leading ./ ignored)")
    w("")
    for s, d in stores.items():
        dr = [r for r in d["rows"] if r["cls"] == "D"]
        dup = [r for r in dr if r["dup"]]
        w(f"- {s}: {len(dup)} of {len(dr)} D bullets duplicate a globs: entry of their own page")
        for r in dr:
            if not r["dup"]:
                w(f"  - NOT duplicate: {r['stem']} L{r['line']} span `{r['first']}` page globs {r['globs']}")
    w("")
    w("## Non-A,B,C,D,E rows worth listing: class F, P-other (PROJECT and LOCAL only)")
    w("")
    for s in ("PROJECT", "LOCAL"):
        for r in stores[s]["rows"]:
            if r["cls"] in ("F", "Pother", "NB-atom"):
                w(f"- {s} {r['cls']} {r['stem']} L{r['line']} [{r['sec']}] {clip(r['text'], 110)}")
    w("")
    w("## LEGAL edge bullets that ALSO carry a code-spanned same-store x without a raw [[x]] in the bullet block (ESTIMATE; second reading of the draft A rule)")
    w("")
    for s, d in stores.items():
        lr = [r for r in d["rows"] if r["cls"] == "LEGAL" and r.get("legal_a")]
        tg = [(r, t) for r in lr for t in r["legal_a"]]
        w(f"### {s}: {len(lr)} bullets, {len(tg)} pairs: {sum(1 for _, t in tg if t[3])} mutual, {sum(1 for _, t in tg if not t[3])} one-sided")
        for r, t in tg:
            w(f"- {r['stem']} L{r['line']} [{r['sec']}] target {t[2]} [{t[0]}] {'mutual' if t[3] else 'ONE-SIDED'} | {clip(r['text'], 100)}")
    w("")
    w("## Side checks (ESTIMATE)")
    w("")
    for s, d in stores.items():
        w(f"- {s}: NB-para-cont (wrapped remainder of a U / NB-para line) {sum(1 for r in d['rows'] if r['cls'] == 'NB-para-cont')}; CMT (U or paragraph line inside an HTML comment) {sum(1 for r in d['rows'] if r['cls'] == 'CMT')}")
        for r in d["rows"]:
            if r["cls"] == "B":
                w(f"- {s} B row {r['stem']} L{r['line']} code-spanned [[x]] names {r['bnames']} | {clip(r['text'], 90)}")
    print("\n".join(L))


if __name__ == "__main__":
    main()
