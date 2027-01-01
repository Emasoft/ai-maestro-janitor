import sys, json, threading, time, shutil, subprocess, os
from pathlib import Path
REPO = Path("<repo>")
OUT = REPO / "reports_dev/sonnet-worker/d8-preconditions"
sys.path.insert(0, str(REPO / "tests/harness"))
import redos_load_harness as h

def load1():
    return float(subprocess.check_output(["sysctl", "-n", "vm.loadavg"]).decode().split()[1])

idx = sys.argv[1]
waited = 0
while load1() > 12 and waited < 600:
    time.sleep(30); waited += 30
load_start = load1()
claude = shutil.which("claude")
mod_dir = REPO / "hooks" / h.MOD
run = h.run_probe(claude, mod_dir, h.PROBE_TIMEOUT_S, threading.Event())
load_end = load1()
(OUT / f"run{idx}-output.txt").write_text(run.output, encoding="utf-8")
j = h.judge_probe(run.output, run.expected, h.declared_rows(mod_dir))
out = {
 "run": idx, "load_start": load_start, "load_end": load_end, "waited_s": waited,
 "claude_exit": run.exit_code, "timed_out": run.timed_out, "aborted": run.aborted,
 "seconds": round(run.seconds, 1), "output_bytes": len(run.output.encode()),
 "rows_n": len(j.rows),
 "rows": {k: [v["kind"], v["verdict"], v["test"], v["status"]] for k, v in j.rows.items()},
 "linear_linear": sum(1 for v in j.rows.values() if v["kind"] == "linear" and v["verdict"] == "linear"),
 "mutant_superlinear": sum(1 for v in j.rows.values() if v["kind"] == "mutant" and v["verdict"] == "superlinear"),
 "out_of_rounds": [k for k, v in j.rows.items() if v["verdict"] == "out-of-rounds"],
 "escaped": [k for k, v in j.rows.items() if v["verdict"] == "escaped"],
 "z41": j.z41, "valid": j.valid, "invalid_reason": j.invalid_reason,
 "status": j.status, "n_pass": j.n_pass, "n_fail": j.n_fail, "collateral": j.collateral,
}
(OUT / f"run{idx}-summary.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps(out))
