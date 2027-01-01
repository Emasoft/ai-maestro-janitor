"""Loaded reruns: N probe runs under own perl load workers (own Popen handles only), added ONE AT A TIME, never added at 1-min load >= 45; 1-min load > 60 at any sample kills all own workers and the probe group, waits for load < 45, re-ramps, redoes the run."""
import json, os, signal, subprocess, sys, threading, time
from pathlib import Path

S = Path(sys.argv[1])
N_RUNS = int(sys.argv[2])
STOP_ADD, ABORT_ABOVE, RESUME_BELOW, LOW_BAND, HIGH_BAND, TARGET_N = 45.0, 60.0, 45.0, 42.0, 56.0, 40
CAP, MAX_ABORTS, MAX_WORKERS = 1500, 15, 60
CLAUDE = "~/.local/bin/claude"
BUSY = ["/usr/bin/perl", "-e", "1 while 1"]
MEM = ["/usr/bin/perl", "-e", "$a=\"a\" x 33554432; while(1){$b=$a; substr($b,0,1)=\"b\"; $c=$b; substr($c,1,1)=\"c\"}"]
OUT = S / "runs-rerun-load2"
OUT.mkdir(exist_ok=True)
workers = []  # (Popen, kind)
results = {"orchestrator_pid": os.getpid(), "runs": [], "aborted": [], "probe_pids": [], "worker_pids": [], "worker_kills": []}
save = lambda: (S / "results-rerun-load2.json").write_text(json.dumps(results, indent=1))


def load1() -> float:
    return float(subprocess.check_output(["sysctl", "-n", "vm.loadavg"]).decode().split()[1])


def add_worker():
    kind = "mem" if len(workers) % 10 in (2, 5, 8) else "busy"
    p = subprocess.Popen(BUSY if kind == "busy" else MEM, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    workers.append((p, kind))
    results["worker_pids"].append((p.pid, kind))
    save()


def kill_workers(n=None):
    victims = workers[:] if n is None else workers[-n:]
    for p, kind in victims:
        p.kill()
    for p, kind in victims:
        p.wait()
        workers.remove((p, kind))
        results["worker_kills"].append((p.pid, "gone" if subprocess.run(["kill", "-0", str(p.pid)], capture_output=True).returncode != 0 else "STILL ALIVE"))
    save()


def wait_below(limit, maxwait=3600):
    t0 = time.time()
    while load1() >= limit and time.time() - t0 < maxwait:
        time.sleep(15)
    return load1()


def adjust():
    """Ramp by COUNT (one worker per 10 s, never while 1-min load >= STOP_ADD) because the 1-min average lags ~60 s and a reading-only ramp overshot past 60; then trim or top up until three reads 10 s apart sit in the band."""
    t0 = time.time()
    while len(workers) < TARGET_N:
        if load1() >= STOP_ADD:
            break
        add_worker()
        time.sleep(10)
    good = 0
    while time.time() - t0 < 2400:
        la = load1()
        if la > HIGH_BAND:
            if workers:
                kill_workers(1)
            good = 0
            time.sleep(30)
        elif la < LOW_BAND:
            if len(workers) < MAX_WORKERS and la < STOP_ADD:
                add_worker()
            good = 0
            time.sleep(30)
        else:
            good += 1
            if good >= 3:
                return la
            time.sleep(10)
    return load1()


def one_run(tag, attempt):
    la0 = adjust()
    t0 = time.time()
    samples = [la0]
    p = subprocess.Popen([CLAUDE, "plugin", "test", str(S / "shell")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True, text=True)
    results["probe_pids"].append(p.pid)
    save()
    chunks = []
    th = threading.Thread(target=lambda: chunks.append(p.stdout.read()))
    th.start()
    status = "ok"
    while p.poll() is None:
        time.sleep(5)
        samples.append(load1())
        if samples[-1] > ABORT_ABOVE:
            os.killpg(p.pid, signal.SIGKILL)  # the group this script created
            kill_workers()
            status = "aborted-load"
            break
        if time.time() - t0 > CAP:
            os.killpg(p.pid, signal.SIGKILL)
            status = "aborted-timeout"
            break
    p.wait()
    th.join()
    text = chunks[0] if chunks else ""
    (OUT / (f"{tag}.txt" if status == "ok" else f"{tag}-att{attempt}-{status}.txt")).write_text(text)
    return status, dict(tag=tag, exit=p.returncode, secs=round(time.time() - t0, 1), load_before=la0, load_after=load1(), load_min=min(samples), load_max=max(samples), pid=p.pid, workers=len(workers))


print("start loadavg", load1(), "orch pid", os.getpid(), flush=True)
done, attempt = 0, 0
try:
    while done < N_RUNS and len(results["aborted"]) < MAX_ABORTS:
        attempt += 1
        tag = f"l{done + 1:02d}"
        status, info = one_run(tag, attempt)
        if status == "ok":
            results["runs"].append(info)
            done += 1
            print("run", tag, info, flush=True)
        else:
            info["status"] = status
            results["aborted"].append(info)
            print("ABORT", tag, info, flush=True)
            kill_workers()
            print("resumed at load", wait_below(RESUME_BELOW), flush=True)
        save()
finally:
    kill_workers()
    print("finished runs", done, "aborts", len(results["aborted"]), "workers killed", len(results["worker_kills"]), flush=True)
