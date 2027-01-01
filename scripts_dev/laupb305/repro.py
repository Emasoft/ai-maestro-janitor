"""TRDD-LAUPB305 reproducer: N sequential `claude plugin test` runs, output captured either to a FILE fd or through a PIPE read to EOF."""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
from run_secret_shield_tests import _PLUGIN_JSON, _run_in_own_session, assemble_plugin_dir  # noqa: E402

PASS_RE = re.compile(r"^\s*(\d+) pass\s*$", re.MULTILINE)
FAIL_RE = re.compile(r"^\s*(\d+) fail\s*$", re.MULTILINE)
ARMS = ("file", "pipe", "gate")
ALL_ARMS = ("file", "pipe", "text", "poll", "gate")
assert _PLUGIN_JSON.is_file()


def load1() -> float:
    return float(subprocess.run(["sysctl", "-n", "vm.loadavg"], capture_output=True, text=True, check=True).stdout.split()[1])



def judge(data: bytes, expected: list[str]) -> tuple[bool, int, bool]:
    text = data.decode("utf-8", errors="replace")
    missing = [rel for rel in expected if re.search(rf"^{re.escape(rel)}:\s*$", text, re.MULTILINE) is None]
    has_counts = bool(PASS_RE.findall(text)) and bool(FAIL_RE.findall(text))
    return has_counts, len(missing), (not has_counts) or bool(missing)


def one_run(method: str, claude: str, mod_dir: Path, out_dir: Path, index: int) -> dict[str, object]:
    """Arms: file (stdout to a regular file, size read at exit and 3 s later), pipe (bytes, communicate to EOF), gate (the real _run_in_own_session)."""
    t0 = time.monotonic()
    raw = out_dir / f"{method}-{index:02d}.raw"
    size_exit = size_late = None
    with tempfile.TemporaryDirectory(prefix="laupb305-") as tmp_name:
        tmp = Path(tmp_name)
        expected = assemble_plugin_dir(tmp, "secret-shield", mod_dir)
        cmd = [claude, "plugin", "test", str(tmp)]
        if method == "file":
            with raw.open("wb") as fh:
                proc = subprocess.Popen(cmd, cwd=str(tmp), stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
                try:
                    proc.wait(timeout=300)
                except BaseException:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=30)
                    raise
                code = proc.returncode
                size_exit = raw.stat().st_size
                data_exit = raw.read_bytes()
                time.sleep(3)
                size_late = raw.stat().st_size
            data = raw.read_bytes()
        elif method in ("text", "poll"):
            # text: text-mode communicate(timeout=300) exactly as the gate does but inline; poll: communicate(timeout=0.5) repeated, as run_probe does
            proc = subprocess.Popen(cmd, cwd=str(tmp), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
            deadline = time.monotonic() + 300
            try:
                while True:
                    try:
                        text_out, _ = proc.communicate(timeout=300 if method == "text" else 0.5)
                        break
                    except subprocess.TimeoutExpired:
                        if time.monotonic() > deadline:
                            raise
            except BaseException:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate(timeout=30)
                raise
            code = proc.returncode
            data = data_exit = text_out.encode("utf-8")
        elif method == "pipe":
            proc = subprocess.Popen(cmd, cwd=str(tmp), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                data, _ = proc.communicate(timeout=300)
            except BaseException:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate(timeout=30)
                raise
            code = proc.returncode
            data_exit = data
        else:
            code, text_out = _run_in_own_session(cmd, tmp, 300)
            data = data_exit = text_out.encode("utf-8")
    has_counts, n_missing, truncated_late = judge(data, expected)
    _, _, truncated_exit = judge(data_exit, expected)
    text = data.decode("utf-8", errors="replace")
    lines = text.split("\n")
    grew = size_exit is not None and size_late is not None and size_late > size_exit
    rec: dict[str, object] = {
        "method": method, "index": index, "exit": code, "bytes": len(data), "bytes_at_exit": len(data_exit), "size_exit": size_exit, "size_late": size_late,
        "grew_after_exit": grew, "lines": text.count("\n"), "last_line": lines[-1] if lines[-1] else (lines[-2] if len(lines) > 1 else ""),
        "ends_with_newline": text.endswith("\n"), "has_counts": has_counts, "missing_headers": n_missing, "truncated": truncated_late,
        "truncated_at_exit": truncated_exit, "secs": round(time.monotonic() - t0, 2), "load1_after": load1(), "raw": str(raw),
    }
    # keep every cut or grown output as evidence, and run 0 of each arm as the complete baseline
    if truncated_late or truncated_exit or grew or index == 0:
        raw.write_bytes(data)
    else:
        rec["raw"] = ""
        raw.unlink(missing_ok=True)
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=40, help="runs PER ARM; arms alternate file, pipe, gate")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--max-load", type=float, default=45.0)
    ap.add_argument("--burners", type=int, default=0, help="CPU burner processes started here, killed by PID at the end")
    ap.add_argument("--arms", default=",".join(ARMS), help=f"comma list from {ALL_ARMS}")
    args = ap.parse_args()
    claude = "~/.local/bin/claude"
    args.out.mkdir(parents=True, exist_ok=True)
    log = args.out / "runs.jsonl"
    arms = tuple(args.arms.split(","))
    assert set(arms) <= set(ALL_ARMS), arms
    bad = {m: 0 for m in arms}
    burners = [subprocess.Popen([sys.executable, "-c", "while True: pass"], start_new_session=True) for _ in range(args.burners)]
    print("burner pids", [b.pid for b in burners], flush=True)
    try:
        with log.open("a", encoding="utf-8") as lf:
            for i in range(args.n):
                for method in arms:
                    before = load1()
                    if before > args.max_load:
                        print(f"refused: load1 {before} > {args.max_load}", file=sys.stderr)
                        return 3
                    rec = one_run(method, claude, REPO / "hooks" / "secret-shield", args.out, i)
                    rec["load1_before"] = before
                    rec["burners"] = args.burners
                    lf.write(json.dumps(rec) + "\n")
                    lf.flush()
                    bad[method] += bool(rec["truncated"] or rec["truncated_at_exit"])
                    print(method, i, "exit", rec["exit"], "bytes", rec["bytes"], "lines", rec["lines"], "counts", rec["has_counts"], "miss", rec["missing_headers"], "grew", rec["grew_after_exit"], "load", before, rec["load1_after"], flush=True)
    finally:
        for b in burners:
            b.kill()
            b.wait(timeout=30)
    print("DONE truncated", bad, "of", args.n, "each", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
