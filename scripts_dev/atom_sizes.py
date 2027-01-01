#!/usr/bin/env python3
"""Read-only: measure atom body sizes across the three janitor memory stores. Never prints bodies."""
import glob, os, re, sys, json

R = "<repo>"
H = os.path.expanduser("~")
STORES = {
    "PROJECT": R + "/.claude/project/memory",
    "LOCAL": H + "/.claude/projects/DRIVE-Code-AI-MAESTRO-JANITOR-ai-maestro-janitor/memory",
    "USER": H + "/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory",
}
HDR = re.compile(r"^\^(ATOM-[A-Z0-9-]+) \[(.*)")
PROPS = ("ocd", "lmd", "type", "trdd", "status", "claude_mem_ref", "claude_mem_hash", "superseded-by", "measured")


def props(rest):
    out = {}
    for k in PROPS:
        m = re.search(r"(?:^|, |\[)%s: ([^,\]]*)" % re.escape(k), rest)
        if m:
            out[k] = m.group(1).strip()[:60]
    return out


rows = []
for s, d in STORES.items():
    for f in sorted(glob.glob(d + "/**/*.md", recursive=True)):
        try:
            lines = open(f, errors="replace").read().split("\n")
        except OSError:
            continue
        cur = None
        fence = False
        for l in lines:
            m = HDR.match(l)
            if m:
                if cur:
                    rows.append(cur)
                fence = False
                cur = {"store": s, "page": os.path.basename(f), "id": m.group(1), "total": 0, "nonblank": 0, "chars": 0, "props": props(m.group(2))}
                continue
            if cur is not None:
                if l.startswith("```"):
                    fence = not fence
                if not fence and re.match(r"^#{1,2} ", l):
                    rows.append(cur)
                    cur = None
                    continue
                cur["total"] += 1
                cur["chars"] += len(l) + 1
                if l.strip():
                    cur["nonblank"] += 1
        if cur:
            rows.append(cur)

if len(sys.argv) > 1 and sys.argv[1] == "json":
    print(json.dumps(rows))
    sys.exit(0)
for s in STORES:
    r = [x for x in rows if x["store"] == s]
    print(f"== {s}: atoms={len(r)} >40={sum(x['nonblank']>40 for x in r)} >100={sum(x['nonblank']>100 for x in r)} (nonblank body lines); total-lines >40={sum(x['total']>40 for x in r)} >100={sum(x['total']>100 for x in r)}")
rows.sort(key=lambda x: -x["nonblank"])
print("== top 15 overall (nonblank/total lines)")
for x in rows[:15]:
    print(x["store"], x["page"], x["id"], x["nonblank"], x["total"], x["chars"], x["props"])
print("== top 5 per store")
for s in STORES:
    for x in [y for y in rows if y["store"] == s][:5]:
        print(s, x["page"], x["id"], x["nonblank"], x["total"], x["props"])
