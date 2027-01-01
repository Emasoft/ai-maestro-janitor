#!/usr/bin/env bash
# Memory of the parallel lane (TRDD-VD8UAXGF part 3): one --redact pass with the DEFAULT jobs and time limits over copies of the 8 largest
# real JSONL transcripts of 40 to 64 MiB (not modified in the last 10 minutes), then restore and cmp. Samples every second the largest
# resident set of one worker.ts process and the largest sum over all of them. The work dir holds real secrets and is always deleted.
# Usage: mem8.sh <work-dir inside os.tmpdir()> <src checkout> <results dir>
set -u
ACC=$1
SRC=$2
OUT=$3
case "$ACC" in "${TMPDIR%/}"/*) ;; *) echo "work dir must be inside TMPDIR"; exit 9 ;; esac
trap 'rm -rf "$ACC"' EXIT
mkdir -p "$ACC/orig" "$ACC/tree" "$ACC/vault" "$OUT"
uptime
find "$HOME/.claude/projects" -type f -name "*.jsonl" -size +40960k -size -65537k -mmin +10 -exec /usr/bin/stat -f "%z %N" {} + | sort -rn | awk "NR <= 8 {print \$1}" > "$OUT/sizes.txt"
find "$HOME/.claude/projects" -type f -name "*.jsonl" -size +40960k -size -65537k -mmin +10 -exec /usr/bin/stat -f "%z %N" {} + | sort -rn | awk "NR <= 8" | cut -d" " -f2- > "$ACC/files.txt"
echo "files=$(grep -c . "$ACC/files.txt") total_bytes=$(awk "{t += \$1} END {print t + 0}" "$OUT/sizes.txt")"
i=0; while IFS= read -r f; do i=$((i + 1)); cp "$f" "$ACC/orig/f$i.jsonl"; cp "$f" "$ACC/tree/f$i.jsonl"; done < "$ACC/files.txt"
KB=$(du -sk "$ACC" | awk "{print \$1}")
echo "work_kb=$KB"
if [ "$KB" -gt 4194304 ]; then echo "over the 4 GB cap"; exit 9; fi
export SECRETS_SHIELD_VAULT_DIR="$ACC/vault"
sample() {
  local one=0 sum=0
  while [ -e "$ACC/sampling" ]; do
    ps -eo rss,command > "$ACC/ps.txt"
    read -r o s < <(awk "/shield_scan\/worker\.ts/ {if (\$1 > m) m = \$1; t += \$1; n++} END {print m + 0, t + 0}" "$ACC/ps.txt")
    if [ "$o" -gt "$one" ]; then one=$o; fi
    if [ "$s" -gt "$sum" ]; then sum=$s; fi
    echo "$one $sum" > "$ACC/peak.txt"
    sleep 1
  done
}
touch "$ACC/sampling"; echo "0 0" > "$ACC/peak.txt"; sample &
START=$(date +%s)
bun "$SRC/scripts/shield_scan/scan.ts" --redact --min-age-minutes 0 --out "$ACC/findings.jsonl" "$ACC/tree" > "$ACC/scan.out" 2> "$ACC/scan.err"
RC=$?
rm -f "$ACC/sampling"; wait
read -r ONE SUM < "$ACC/peak.txt"
echo "scan_exit=$RC scan_s=$(( $(date +%s) - START )) worker_peak_one_kib=$ONE worker_peak_sum_kib=$SUM"
cp "$ACC/scan.out" "$ACC/scan.err" "$ACC/findings.jsonl" "$OUT/"
uptime
bun "$SRC/scripts/shield_scan/restore.ts" "$ACC/tree" > "$ACC/restore.out" 2> "$ACC/restore.err"
echo "restore_exit=$?"
cp "$ACC/restore.out" "$ACC/restore.err" "$OUT/"
for f in "$ACC"/orig/*.jsonl; do if cmp -s "$f" "$ACC/tree/$(basename "$f")"; then echo "same $(basename "$f")"; else echo "DIFF $(basename "$f")"; fi; done
