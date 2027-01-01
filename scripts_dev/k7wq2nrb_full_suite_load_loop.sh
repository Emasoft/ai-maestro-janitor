#!/bin/bash
# TRDD-K7WQ2NRB step 0 — loop the FULL suite in the configuration that actually fails
# (`uv run pytest -n auto`, the soak9 shape), sampling host load throughout each run and
# preserving every run's complete output. A pass here is a data point on the load axis; a
# failure is the prize, because row 2 now prints the child's stderr instead of discarding it.
#
# Stops early when a capture_all_logins row fails (that is the capture we are paying for),
# or when the STOP sentinel appears in the report dir. Bounded by MAX_RUNS either way.
set -u

REPO=~/Code/AI-MAESTRO-JANITOR/ai-maestro-janitor
MAX_RUNS=${MAX_RUNS:-30}
# Measured 2026-09-05: a green `-n auto` full suite is 78-119 s here, so runs are cheap and the
# budget buys many in-config points. The cap is set against THIS environment's green baseline,
# not against soak9's 822 s — that run's plugin set is not reproducible here (it reports a
# `subtests` counter nothing in this repo has ever declared), so calibrating against it would
# mean calibrating against an environment we cannot produce.
RUN_TIMEOUT=${RUN_TIMEOUT:-1200}
# A PASSING run this slow is itself evidence about the regime, so it earns a marker line
# rather than an unremarkable ledger row.
SLOW_RUN_S=${SLOW_RUN_S:-250}
REPORT_DIR="$REPO/reports/suite-failures/$(date +%Y%m%d_%H%M%S%z)-k7wq2nrb-full-suite-loop"
mkdir -p "$REPORT_DIR"
LEDGER="$REPORT_DIR/ledger.tsv"
printf 'run\texit\tload_start(1m/5m/15m)\tload_end(1m/5m/15m)\tduration_s\tsummary\n' > "$LEDGER"

# ALL THREE averages, as `1m/5m/15m`. The 1-minute figure alone is useless here: back-to-back
# runs mean a run's `load_start` IS the decaying tail of the previous run's 14 workers, which
# is not ambient load and must not be compared against a foreign-load reading. The 15-minute
# figure is what separates "my own tail" from sustained foreign load — soak9's meta shows
# 15.53/16.00/15.44, flat across all three, which is the signature of the real thing.
load_now() { uptime | sed -n 's/.*load averages*: *//p' | tr -d ',' | awk '{print $1"/"$2"/"$3}'; }

for i in $(seq 1 "$MAX_RUNS"); do
  [ -e "$REPORT_DIR/STOP" ] && { echo "STOP sentinel — halting before run $i"; break; }

  out="$REPORT_DIR/run_$i.txt"
  loadlog="$REPORT_DIR/load_$i.tsv"
  : > "$loadlog"
  ( while :; do printf '%s\t%s\n' "$(date +%H:%M:%S)" "$(load_now)" >> "$loadlog"; sleep 15; done ) &
  sampler=$!

  start_epoch=$(date +%s)
  l_start=$(load_now)
  # A per-run cap is not belt-and-braces: the card predicts a SECOND failure shape in which
  # `capture_one`'s untimed `communicate()` never returns (a live grandchild holds the pipe),
  # and an uncapped pytest would then wedge the whole loop with nothing in the ledger.
  # exit 124 IS that observation, not an accident.
  # `--kill-after`: a bare TERM goes to `uv` only, and the chain uv -> pytest -> N execnet
  # workers -> /bin/sh -> `sleep 600` has several places to break — worst exactly in the
  # scenario the cap exists for, a worker wedged draining a pipe. Without the follow-up KILL
  # the loop would start the next run into a polluted box, manufacturing the cross-RUN state
  # this card lists as UNTESTED (line 77) instead of measuring it.
  ( cd "$REPO" && timeout --kill-after=30 "$RUN_TIMEOUT" uv run pytest -n auto ) > "$out" 2>&1
  rc=$?
  l_end=$(load_now)
  kill "$sampler" 2>/dev/null; wait "$sampler" 2>/dev/null

  dur=$(( $(date +%s) - start_epoch ))
  summary=$(grep -E '^(=+ )?[0-9]+ (failed|passed)' "$out" | tail -1)
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$i" "$rc" "$l_start" "$l_end" "$dur" "$summary" >> "$LEDGER"

  # Survivor census. `pgrep -f` would match its own shell, so snapshot first and grep the file.
  # This is not tidying — a non-zero count IS the first direct evidence for the cross-run-state
  # hypothesis, so it is RECORDED and never silently killed.
  ps -eo pid,ppid,etime,command > "$REPORT_DIR/ps_after_$i.txt"
  # Snapshotting first defeats grep's OWN self-match, but not the INVOKER's: a `zsh -c`
  # wrapper (or this script's own argv) carries the census pattern in its command line and
  # lands in the snapshot as a false survivor. Measured 2026-09-05 — the first census reported
  # exactly one "survivor" and it was the shell running the census.
  # The first fix filtered argv TEXT (`shell-snapshots|k7wq2nrb_full_suite`), which trades a
  # LOUD false positive for a SILENT false negative: a real orphan whose argv happens to carry
  # the repo path would be dropped and the census would confidently print 0. Discriminate on
  # identity and on the EXECUTABLE instead — a `zsh -c` wrapper cannot match `.venv/bin/python3`
  # however it quotes the pattern, and a real `sleep 600` owns the whole command field.
  # THIRD version of this pattern, because the first two could not see what they claimed to
  # count. MEASURED against a live 14-worker run (2026-09-05): an xdist worker's argv is
  #   <repo>/.venv/bin/python3 -u -c import sys;exec(eval(sys.stdin.readline()))
  # execnet ships the real code over STDIN, so the token `execnet` is never in argv, and
  # `popen-gw` is a tmp DIRECTORY name that appears only inside tracebacks. The previous
  # pattern therefore matched NOTHING and would have printed a permanent, silent 0 — the
  # false-negative failure the version before it was written to fix.
  # Match the bootstrap SHAPE instead, scoped to this repo's interpreter so another project's
  # python cannot count, and keep the grandchild arm (a real `sleep 600` owns its whole
  # command field). `$2!=me` is NOT protection: an orphan is reparented to init, so its PPID
  # is 1, never this script's pid.
  survivors=$(awk -v me="$$" -v pp="$PPID" '$1!=me && $1!=pp' "$REPORT_DIR/ps_after_$i.txt" \
    | grep -cE "$REPO/\.venv/bin/python3 -u -c|[[:space:]]sleep 600$")
  [ "$survivors" -gt 0 ] && echo "run $i: $survivors possible survivor(s) — see ps_after_$i.txt" \
    >> "$REPORT_DIR/survivors.log"

  # Label the triple. An unlabelled `load_start=34.46/26.88/20.10` reads as one quantity with
  # slashes in it — the exact conflation the 1m/5m/15m change exists to prevent.
  [ "$dur" -gt "$SLOW_RUN_S" ] && echo "run $i: ${dur}s (>${SLOW_RUN_S}s) exit=$rc load_start(1m/5m/15m)=$l_start" \
    >> "$REPORT_DIR/slow-runs.log"

  # Stop on the EXIT CODE, never on an output format. A `FAILED tests/...` short-summary line
  # exists only because of pytest's `-r` default, and a timed-out or crashed run prints no
  # summary at all — tying the loop's only exit lever to a rendering detail is how a loop
  # burns its whole budget and stops on nothing. Non-zero is unambiguous; grep only CLASSIFIES.
  if [ "$rc" -ne 0 ]; then
    if [ "$rc" -eq 124 ]; then
      what="TIMEOUT after ${RUN_TIMEOUT}s — the predicted communicate() hang shape"
    elif grep -qE 'test_capture_all_logins' "$out"; then
      what="capture_all_logins failure — the shape this card is named for"
    else
      # CONTINUE, do not stop. This suite has known unrelated flakes under load (Q8PNPRTW's
      # eleven; TRDD-CI9AC02Y's branch_protection rows), so stopping on ANY red would spend
      # the whole 30-run budget on the FIRST unrelated flake and capture nothing. The stop
      # decision is the CLASSIFICATION; `rc` is only what makes 124 detectable at all.
      # Name the tests. A line carrying only run number + exit code cannot be deduped by
      # `sort | uniq -c` (every run number is unique), so the log would have to be read by
      # opening each run_$i.txt — which defeats having a log. With names, the same known flake
      # collapses on read and a NEW one stands out, which is the only thing worth noticing here.
      failed=$(grep -E '^(FAILED|ERROR) ' "$out" | head -3 | tr '\n' ' ')
      echo "run $i: unrelated failure (exit $rc) — CONTINUING; $failed; see $out" >> "$REPORT_DIR/unrelated.log"
      continue
    fi
    echo "run $i STOPPED THE LOOP: $what
output: $out" | tee "$REPORT_DIR/CAPTURED.txt"
    break
  fi
done

echo "done. ledger: $LEDGER"
