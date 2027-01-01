import re, shutil, subprocess, sys, time
from pathlib import Path

W = Path("<repo>/.claude/worktrees/herdr-recovery")
S = Path(__file__).parent
SRC = W / "scripts/lib/herdr_recovery.py"
KEEP = S / "herdr_recovery.py.pristine"
def wait_load():
    give_up = time.time() + 30 * 60
    while time.time() < give_up:
        out = subprocess.run(["top", "-l", "2", "-n", "0", "-s", "1"], capture_output=True, text=True).stdout
        idle = float(re.findall(r"([\d.]+)% idle", out)[-1])
        if 100 - idle <= 70:
            return 100 - idle
        time.sleep(30)
    print("LOAD never fell to 70% for 30 minutes - remaining runs NOT run", flush=True)
    sys.exit(3)


def pytest(*args):
    busy = wait_load()
    p = subprocess.run(["uv", "run", "-q", "--project", str(W), "--with", "pytest", "python", "-m", "pytest", "--rootdir", str(W), "-q", "-p", "no:cacheprovider", *args], capture_output=True, text=True, cwd=W)
    return p.returncode, p.stdout + p.stderr, busy


if sys.argv[1] == "files":
    for name in ("test_herdr_recovery.py", "test_global_chore_blackout.py", "test_harness_backend.py"):
        rc, out, busy = pytest(str(W / "tests" / name))
        (S / f"{name}.log").write_text(out)
        print(f"FILE {name} rc={rc} busy={busy:.0f}% :: {out.strip().splitlines()[-1]}", flush=True)
    if any(" rc=0 " not in line for line in (S / "files-final.txt").read_text().splitlines() if line.startswith("FILE ")):
        sys.exit(4)

# (label, unique substring of one source line, replacement line, pytest -k)
M = [
    ("agent", "or entry.get(\"agent\") != \"claude-code\":", "        if not isinstance(address, str):", "not_claude_code"),
    ("live", "    if info.get(\"state\") != \"live\":", "    if False:", "not_live"),
    ("working", "    if status_word(info) != \"working\":", "    if False:", "not_working"),
    ("wait-line-on-reread", "^    if screen.wait_rows_up is None:", "    if False:", "gone_on_the_re_read"),
    ("draft", "^    if screen.draft:", "    if False:", "over_a_draft"),
 ("account-changed", "account_changed_at is None or account_changed_at <= started", "    if False:", "without_an_account_change"),
    ("account-after-wait", "account_changed_at is None or account_changed_at <= started", "    if account_changed_at is None:", "from_before_the_wait"),
    ("future-stamp", "isinstance(t, int) and t <= self.now]", "        known = [t for t in (account.get(\"changed_at\"), rotation_at) if isinstance(t, int)]", "from_the_future"),
    ("account-unreadable", "if current is not None and current != account.get(\"fp\"):", "        if current != account.get(\"fp\"):", "account_cannot_be_read"),
    ("attempted", "    if attempted is not None:", "    if False:", "second_attempt"),
    ("cooldown", "now - last_attempt_at < COOLDOWN_S:", "    if False:", "cooldown_holds"),
    ("unknown-process", "if not isinstance(pid, int) or not isinstance(turn, int):", "    if False:", "process_is_unknown"),
    ("turn-on-reread", "if why is None and wait_key(address, info) != key:", "        if False:", "turn_changes"),
    ("outcome", "if outcome != \"stopped\":", "        if False:", "sends_nothing"),
    ("post-idle", "if word != \"idle\" or", "        if screen.wait_rows_up is not None or not screen.has_input_box or screen.draft:", "sends_nothing"),
    ("post-wait", "if word != \"idle\" or", "        if word != \"idle\" or not screen.has_input_box or screen.draft:", "sends_nothing"),
    ("post-box", "if word != \"idle\" or", "        if word != \"idle\" or screen.wait_rows_up is not None or screen.draft:", "sends_nothing"),
    ("post-draft", "if word != \"idle\" or", "        if word != \"idle\" or screen.wait_rows_up is not None or not screen.has_input_box:", "sends_nothing"),
    ("wait-line", "waiting = is_retry_wedge(row) and", "            waiting = True", "without_the_wait_line"),
    ("usage-limit-only", "waiting = is_retry_wedge(row) and", "            waiting = is_retry_wedge(row)", "not_a_usage_limit"),
    ("column-0", "glyph = row[:1]", "        glyph = row.lstrip()[:1]", "quoted_limit"),
    ("transcript-stop", "^            break", "            pass", "quoted_limit"),
 ("status-row-stop", "distance if waiting else None, retry)", "            if waiting: return Screen(True, draft, distance, retry)", "quoted_limit"),
    ("prompt-glyph", "if not field_rows or not field_rows[0].startswith(", "    if not field_rows:", "another_mode"),
    ("report-mode", "if mode == \"report\" else", "        note = why or \"\"", "report_is_the_default"),
    ("kill-switch", "    if kill_switch:", "    if False:", "kill_switch_calls"),
    ("off", "if mode == \"off\":", "        if False:", "off_calls_nothing"),
 ("core-stopped", "raise HcError(\"herdr core is not running\")", "                pass", "stopped_core"),
    ("wait-start-from-transcript", "# read on every check:", "            pass", "before_the_first_sighting"),
    ("wait-start-refreshed", "        if started is not None:", "        if started is not None and \"started\" not in wait:", "moves_the_start_forward"),
    ("last-request-not-last-record", "if record.get(\"type\") == \"api-request\":", "            if True:", "before_the_first_sighting"),
    ("freed-needs-line-gone", "if screen.wait_rows_up is None and word == \"working\":", "        if word == \"working\":", "stays_after_the_stop_key"),
]
shutil.copy(SRC, KEEP)
only = sys.argv[2:] 
try:
    for label, needle, new, k in M:
        rows = KEEP.read_text().splitlines()
        anchored = needle.startswith("^")
        hits = [i for i, r in enumerate(rows, 1) if (r.startswith(needle[1:]) if anchored else needle in r)]
        if len(hits) != 1:
            print(f"MUT {label}: needle hit {len(hits)} lines - not run", flush=True)
            continue
        e = subprocess.run(["fastedit", "edit", str(SRC), "--lines", f"{hits[0]}:{hits[0]}", "--snippet", new], capture_output=True, text=True)
        if SRC.read_bytes() == KEEP.read_bytes():
            print(f"MUT {label}: edit did not apply: {e.stdout} {e.stderr}", flush=True)
            continue
        rc, out, busy = pytest(str(W / "tests/test_herdr_recovery.py"), "-k", k)
        (S / f"mut-{label}.log").write_text(out)
        failed = sorted(set(re.findall(r"^FAILED \S+::(\S+(?: [^-\]]*)*\]?)", out, re.M)))
        verdict = "CONFIRMED" if rc == 1 else "NOT CONFIRMED"
        print(f"MUT {label}: rc={rc} {verdict} :: {out.strip().splitlines()[-1]} :: {failed}", flush=True)
        shutil.copy(KEEP, SRC)
finally:
    shutil.copy(KEEP, SRC)
print("restored identical:", SRC.read_bytes() == KEEP.read_bytes(), flush=True)
