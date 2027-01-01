"""Read-only: which PROJECT atoms hold more than one fact, by three candidate rules. Prints counts and ids."""
import glob, re, sys
R = sys.argv[1]
MARK = re.compile(r"^\^(ATOM-[A-Z0-9-]+) \[")
def atoms():
    for p in sorted(glob.glob(R + "/**/*.md", recursive=True)):
        cur = None; fence = False
        for l in open(p, errors="replace").read().split("\n"):
            if l.startswith(("```", "~~~")): fence = not fence
            m = None if fence else MARK.match(l)
            if m or (not fence and re.match(r"^#{1,6} ", l)):
                if cur: yield cur
                cur = (p.rsplit("/", 1)[1], m[1], []) if m else None
            elif cur: cur[2].append(l)
        if cur: yield cur
def blocks(lines):
    """Blank-line separated blocks outside fences, each with its kind."""
    out = []; b = []; fence = False
    for l in lines + [""]:
        if l.startswith(("```", "~~~")): fence = not fence
        if l.strip() == "" and not fence:
            if b: out.append(b); b = []
        else: b.append(l)
    return out
def kind(b):
    if b[0].startswith(("```", "~~~")): return "code"
    if all(l.lstrip().startswith("|") for l in b): return "table"
    if re.match(r"^(\s{0,3})([-*+]|\d+[.)]) ", b[0]): return "list"
    return "prose"
rows = []
for page, aid, lines in atoms():
    lines = [l for l in lines if not re.match(r"^\s*reason:", l, re.I)]
    bl = [b for b in blocks(lines) if not re.match(r"^\*\*[^*]+\*\*$", " ".join(b).strip())]
    ks = [kind(b) for b in bl]
    paras = ks.count("prose")
    items = sum(sum(1 for l in b if re.match(r"^([-*+]|\d+[.)]) ", l)) for b in bl)
    bolditems = sum(sum(1 for l in b if re.match(r"^([-*+]|\d+[.)]) \*\*", l)) for b in bl)
    rows.append((page, aid, len("\n".join(lines).strip()), paras, items, bolditems, ks))
n = len(rows); print("atoms", n, "empty", sum(r[2] == 0 for r in rows))
A = lambda r: r[3] >= 2 or r[4] >= 2
B = lambda r: r[3] >= 3 or r[4] >= 2
C = lambda r: r[5] >= 2 or r[3] >= 3
for name, f in (("A paras>=2 or items>=2", A), ("B paras>=3 or items>=2", B), ("C bold items>=2 or paras>=3", C)):
    h = [r for r in rows if f(r)]; big = [r for r in rows if r[2] > 1500]
    print(f"{name}: {len(h)} hits; {sum(1 for r in h if r[2]>1500)} of the {len(big)} over 1500 chars; median size {sorted(r[2] for r in h)[len(h)//2] if h else 0}")
import collections
print("paras", sorted(collections.Counter(min(r[3],6) for r in rows).items())); print("items", sorted(collections.Counter(min(r[4],8) for r in rows).items()))
if len(sys.argv) > 2:
    for r in rows:
        if A(r) : print(r[0][:60], r[1], r[2], "paras", r[3], "items", r[4], "bold", r[5])
# The proposed rule: two or more top-level list items, unless the list is a roster (most items start with a name in code or a link).
def items_of(aid_lines):
    fence = False; out = []
    for l in aid_lines:
        if l.startswith(("```", "~~~")): fence = not fence
        m = None if fence else re.match(r"^(?:[-*+]|\d+[.)]) (.*)", l)
        if m: out.append(m[1])
    return out
hit = roster = 0; names = []
for page, aid, lines in atoms():
    it = items_of(lines)
    if len(it) < 2: continue
    if sum(1 for x in it if re.match(r"^(\*\*)?(`|\[\[)", x)) * 2 > len(it): roster += 1; names.append(aid)
    else: hit += 1
print("proposed rule hits", hit, "rosters left out", roster, names)
