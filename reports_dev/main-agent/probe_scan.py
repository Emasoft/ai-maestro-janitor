"""Run the commit gate's scanner on FAKE values in a temporary tree. Prints which files have findings, never content."""

import json
import random
import string
import subprocess
import sys
import tempfile
from pathlib import Path

repo = Path(sys.argv[1])
shield = repo / "scripts" / "shield_scan"
rng = random.Random(11)


def rand(n, alphabet=string.ascii_letters + string.digits):
    return "".join(rng.choice(alphabet) for _ in range(n))


bs = chr(92)
aws, gh = rand(40), "gh" + "p_" + rand(36)
sk, hf, bearer = "sk-" + rand(48), "hf_" + rand(34, string.ascii_letters), rand(40, string.ascii_letters)
lines = {
    "control-token": '{"m":"token ' + gh + '"}',
    "aws-after-escape": '{"m":"x' + bs + "nAWS_SECRET_" + "ACCESS_KEY=" + aws + '"}',
    "github-after-escape": '{"m":"x' + bs + "n" + gh + '"}',
    "aws-double-escaped": json.dumps({"m": "x" + bs + "nAWS_SECRET_" + "ACCESS_KEY=" + aws}),
    "sk-glued": '{"m":"key' + sk + '"}',
    "zero-width-token": json.dumps({"m": "token " + gh[:20] + chr(0x200B) + gh[20:]}, ensure_ascii=False),
    "hf-glued": '{"m":"key' + hf + '"}',
    "bearer-escaped-json": json.dumps({"h": json.dumps({"Authorization": "Bearer " + bearer})}),
}
with tempfile.TemporaryDirectory() as tmp:
    tree = Path(tmp) / "tree"
    tree.mkdir()
    for name, line in lines.items():
        for suffix in ("json", "jsonl"):
            (tree / f"{name}.{suffix}").write_text(line + "\n", encoding="utf-8")
        (tree / f"{name}-numbered.txt").write_text("12: " + line + "\n", encoding="utf-8")
    out = Path(tmp) / "findings.jsonl"
    done = subprocess.run(
        ["bun", "--cwd", str(shield), str(shield / "scan.ts"), "--all", "--passes", "secrets,cards", "--out", str(out), str(tree)],
        cwd=shield, capture_output=True, timeout=120, check=False,
    )
    records = [json.loads(raw) for raw in out.read_text(encoding="utf-8").splitlines() if raw.strip()]
    hit = {Path(r.get("path", "")).name for r in records if r.get("type") == "finding"}
    print(f"exit={done.returncode} complete={records[-1].get('complete')}")
    for name in lines:
        files = (f"{name}.json", f"{name}.jsonl", f"{name}-numbered.txt")
        print(f"{name:22}", "  ".join(f"{f[len(name):]}={'caught' if f in hit else 'MISSED'}" for f in files))
