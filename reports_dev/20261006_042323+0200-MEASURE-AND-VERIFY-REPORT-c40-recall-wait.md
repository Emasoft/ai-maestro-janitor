MEASURE-AND-VERIFY-REPORT
C40 (TRDD-ZYX8B2RA) recall-wait measurement, 2026-10-06. Raw: R/reports_dev/c40-bench.txt, script R/reports_dev/c40_bench.py.

## C1D (TRDD-V12ZHM1B) findings [VERIFIED, read card]
- Card: R/design/archived/TRDD-20261001_194511+0200-V12ZHM1B-c1d-memgrep-recall-benchmark.md, lines 41-45.
- Dominant wait named: explicit-file argv form costs ~20x CPU (0.32 s user for 349 files vs 0.016 s for 3 dirs), stretched 4-8x wall by CPU starvation; 0 voluntary ctx switches, 0 block I/O => no lock/disk wait.
- Cases: 349 files 1.4-2.6 s; 3 dirs 0.03-0.04 s; hook e2e 1.2-2.2 s; lint 3 scopes 1.5-3.7 s; cold start 0.01 s. Host NOT idle then (load1 115-170).
- Report cited: R/reports/memgrep-perf/20261001_195106+0200-c1d-recall-bench.md (exists, NOT read by me), bench script scripts_dev/memgrep_bench.py.
- Card says fix belongs to C41 (TRDD-RQMJFJGR) per its approval log; C40 card exists at R/design/tasks/TRDD-20261001_194521+0200-ZYX8B2RA-c40-fix-dominant-recall-wait.md (not read).
- Note: C1D's "3 dirs 0.03 s" was likely the INDEX path; see below.

## Hook invocation [VERIFIED]
- R/scripts/hooks/on-prompt-submit-autorecall.py:216-247 `_recall`: argv = memgrep recall <query> <note files...> --top 3 --use-index, shell=False, timeout _TIMEOUT_S=4.0 (lines 16-17), failure/timeout => "".
- File list built from 3 scopes: `_agent_notes` 62-85 (LOCAL, top-level only), `_scope_pages` 88-103 (PROJECT, USER via memory_scopes.iter_note_files). Today 2 + 77 + 235 = 314 files.
- Why files not dirs: privacy boundary to exclude user-mem/ subtree (lines 62-76).

## Benchmark [VERIFIED, ran, 5 runs each]
- Host NOT idle: uptime load averages 17.95 16.10 10.56 before, 17.34 16.04 10.63 after (35 users). Times inflated vs idle.
- command -v memgrep = ~/.cargo/bin/memgrep (built Oct 5 09:30); memgrep 0.1.0 (unknown, unknown). Repo target/release/memgrep is newer (Oct 5 09:45), not what PATH uses.
- Scope dirs all exist: PROJECT 78 md, LOCAL 4 md, USER 237 md (234 top-level). Each has .memgrep/index.db for PROJECT and USER (checked; LOCAL not checked).

| case | wall s (5 runs) |
|---|---|
| (a) hook shape, 314 files, --top 3 --use-index | 0.476 0.615 0.477 0.556 0.44 |
| (b) 3 dirs, no flags | 3.01 2.57 2.93 2.23 2.37 |
| (b2) 3 dirs --use-index --top 3 | 0.223 0.082 0.12 0.114 0.111 |

- (a) is already under the 1 s target on a loaded host (load ~17). Hook timeout is 4 s; hook e2e not separately timed (also runs `git rev-parse`).
- (b) no --use-index is the SLOW path: ~2.5 s.

## Source locations [VERIFIED read, R/scripts/memgrep/src]
- memory.rs:9105-9170 `cmd_recall_cli`. Key: `root = a.paths.first()` (9141-9144); `use_index` (9145-9151): with --use-index => `index::open_existing(&root).is_some()`; without => `index::is_fresh(&root, &collect_md(&a.paths, hidden))`.
- index.rs:256-264 `open_existing`; index.rs:1552-1600+ `is_fresh` (per-file `file_identity` stat + one SQLite prepare/query per file, for all files); memory.rs:52 `collect_md`; memory.rs:8420 `gather_from_walk` (the fallback when not fresh), 8490 `gather_from_index`.
- Without --use-index and multiple roots, the index belongs to the FIRST root only so the on-disk set != ledger set => is_fresh false => full walk (matches the ~2.5 s). Walk-vs-per-file-identity split INFERRED, not profiled.

## Correctness finding [VERIFIED by running, mechanism INFERRED]
- With --use-index and several roots, only the FIRST root's index.db is queried: `recall ... PROJECT USER --use-index` returned PROJECT notes; swapping the order returned USER notes only. So (b2)'s speed and the hook's (a) speed may come from searching ONE scope's index, not 3. The hook passes LOCAL's files first (first path = a LOCAL file, whose db_path is <file>/.memgrep... or parent; db_path on a file path not examined) so the hook may be searching ONE or ZERO indexes and be walking. Needs a check: which path (index vs walk) hook shape takes and whether results cover all 3 scopes.

## Verdict
- C1D's named wait (explicit-file / multi-root walk CPU cost) still exists in current source: cmd_recall_cli has no multi-index merge; is_fresh is per-file. INFERRED for installed binary (same source lineage; binary Oct 5 09:30, last memgrep src commit 31c2e3b0 on 2026-10-05, binary may predate it; no behavioral difference expected in recall).
- git log --grep for ZYX8B2RA|V12ZHM1B|C40: only docs(trdd) commits (f8cfce65, 3db4719f, 55a9c620, b062432f); NO code fix commit => not fixed.
- Recommended C40 direction (INFERRED): make multi-root recall query every root's index (merge) instead of first-root-only; benchmark the hook shape with HOOK-003 check (not measured; HOOK-003 definition not looked up).
