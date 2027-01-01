#!/usr/bin/env python3
"""Idle assembly for the ReDoS load harness: the spec step 5 precondition (design/specs/redos-load-harness-d8.md).

Scratch driver, zero workers. Runs ONE probe through the harness's own run_probe/judge_probe so the
verdict logic is the harness's, not a copy. Refuses on a busy host with the harness's own ambient test.
Clean means: valid probe, 13 rows, the 6 linear rows `linear`, the 7 mutant rows `superlinear`,
both TRDD-Z41A13XV tests `pass` by exact name, no collateral failures.
Exit 0 clean, 1 not clean, 3 refused (host not idle).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests" / "harness"))
import redos_load_harness as h  # noqa: E402


def main() -> int:
    cores = os.cpu_count() or 1
    samples: list[float] = []
    for i in range(3):
        samples.append(h.system_load())
        if i < 2:
            time.sleep(10)
    head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    print(json.dumps({"kind": "ambient", "head": head, "samples": samples, "cores": cores, "refuse_at": h.AMBIENT_PER_CORE * cores}), flush=True)
    if h.ambient_refused(samples, cores):
        print("REFUSED: host not idle (harness ambient test)", flush=True)
        return 3
    claude = shutil.which("claude")
    if claude is None:
        raise SystemExit("claude not on PATH")
    mod_dir = REPO / "hooks" / h.MOD
    declared = h.declared_rows(mod_dir)
    load_start = h.system_load()
    run = h.run_probe(claude, mod_dir, h.PROBE_TIMEOUT_S, threading.Event())
    load_end = h.system_load()
    out_dir = REPO / "reports_dev" / "redos-load-harness"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S%z")
    raw = out_dir / f"{stamp}-idle-output.txt"
    raw.write_text(run.output, encoding="utf-8")
    j = h.judge_probe(run.output, run.expected, declared)
    verdicts = {rid: r["verdict"] for rid, r in j.rows.items()}
    linear_ok = all(verdicts.get(i) == "linear" for i in h.LINEAR_IDS)
    mutant_ok = all(verdicts.get(i) == "superlinear" for i in h.MUTANT_IDS)
    z41_ok = len(j.z41) == len(h.Z41_TESTS) and all(v == "pass" for v in j.z41.values())
    clean = bool(j.valid and not run.timed_out and len(j.rows) == len(h.ROW_KINDS) and linear_ok and mutant_ok and z41_ok and not j.collateral)
    record = {
        "kind": "idle-assembly",
        "head": head,
        "clean": clean,
        "valid": j.valid,
        "invalid_reason": j.invalid_reason,
        "timed_out": run.timed_out,
        "claude_exit": run.exit_code,
        "seconds": round(run.seconds, 1),
        "load_start": load_start,
        "load_end": load_end,
        "rows": len(j.rows),
        "verdicts": verdicts,
        "z41": j.z41,
        "collateral": j.collateral,
        "pass": j.n_pass,
        "fail": j.n_fail,
        "raw_output": str(raw),
    }
    (out_dir / f"{stamp}-idle-assembly.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record), flush=True)
    return 0 if clean else 1


if __name__ == "__main__":
    sys.exit(main())
