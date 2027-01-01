"""TRDD-LAUPB305: does a JS runtime drop stdout when process.exit() follows a large write, through a pipe vs a regular file?"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TOTAL = 2000 * 100
JS = {
    "one-big-write": "const s = \"x\".repeat(99) + \"\\n\"; process.stdout.write(s.repeat(2000)); process.exit(0);",
    "2000-small-writes": "const s = \"x\".repeat(99) + \"\\n\"; for (let i = 0; i < 2000; i++) process.stdout.write(s); process.exit(0);",
}
RUNTIMES = {"node": "/opt/homebrew/bin/node", "bun": "/PRIVATE"}


def run_once(runtime: str, js: str, sink: str, reader_delay: float, tmp: Path) -> int:
    cmd = [RUNTIMES[runtime], "-e", js]
    if sink == "file":
        out = tmp / "out.txt"
        with out.open("wb") as fh:
            subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, check=True)
        return out.stat().st_size
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    time.sleep(reader_delay)
    data, _ = proc.communicate()
    return len(data)


def main() -> int:
    n = int(sys.argv[1])
    with tempfile.TemporaryDirectory(prefix="exitflush-") as tmp_name:
        tmp = Path(tmp_name)
        for runtime in RUNTIMES:
            for name, js in JS.items():
                for sink, delay in (("file", 0.0), ("pipe", 0.0), ("pipe", 0.3)):
                    sizes = [run_once(runtime, js, sink, delay, tmp) for _ in range(n)]
                    short = [s for s in sizes if s != TOTAL]
                    print(f"{runtime:5} {name:18} {sink:4} reader_delay={delay}: {len(short)}/{n} short; short sizes {sorted(set(short))[:5]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
