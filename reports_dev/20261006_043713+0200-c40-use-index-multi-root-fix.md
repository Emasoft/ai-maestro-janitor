# c40 use-index multi-root fix - BLOCKED on source edit

Tests added to scripts/memgrep/tests/cli.rs (after recall_index_absent_falls_back_to_walk): recall_use_index_with_two_roots_searches_both, find_use_index_with_two_roots_searches_both.
Before-change run (reports_dev/c40-before.txt): both FAIL. Failing assertions: tests/cli.rs:1687 "--use-index with two roots must search both" and tests/cli.rs:1719 "find --use-index with two roots must search both". find does accept --use-index and several paths.

Source edit in scripts/memgrep/src/memory.rs NOT applied (file unchanged; git diff --stat empty). fastedit refused all attempts after 9 tries each:
1. cmd_recall_cli, snippet changing the use_index line to `a.paths.len() <= 1 && open_existing(&root).is_some()`: "Chunk 9105-9183 ... merge line \"// written in the ANSWER's jargon (an identifier, a path, a version) rarely lives on that\" is not a declared snippet line ... model hallucinated on 1 chunk(s). File unchanged."
2. cmd_find_cli, same change: "Chunk 9848-9898 ... unmentioned original line dropped: 'crate::index::open_existing(&root).is_some()' ... File unchanged."
3. cmd_recall_cli, pure insertion of `let use_index = use_index && a.paths.len() <= 1;` after the `};` of the use_index block: "Chunk 9105-9183 ... merge line 'match crate::index::open_existing(&root) {' is not a declared snippet line ... File unchanged."
No fallback write tool used. Help strings, cargo test/clippy/fmt and real-corpus checks not run (nothing to verify without the source change).
Note: `fastedit diff memory.rs` showed stale pre-existing backup diffs (lint_label etc.), not from this task.
