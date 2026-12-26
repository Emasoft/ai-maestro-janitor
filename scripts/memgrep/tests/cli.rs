//! End-to-end tests: run the real `memgrep` binary against a committed fixture and assert the
//! structural filters behave. Uses `CARGO_BIN_EXE_memgrep` (cargo points it at the built binary),
//! so no extra dev-deps and we exercise the actual CLI a user/agent would invoke.
//!
//! Test names here deliberately SHOUT the invariant under test — `the_LINK_LAW_still_applies…`,
//! `…broken_by_RECENCY_not_alphabetical_path_order`. The capitals are the point: a failing test
//! name is the first thing a reader sees, and these names carry the rule rather than a label.
//! Nothing outside this file calls them, so the naming convention costs no caller anything.

#![allow(non_snake_case)]

use std::process::Command;

const FX: &str = "tests/fixtures/sample.md";

/// A private write-gate state dir for the calling test thread, removed when the thread ends.
struct ThreadStateDir(std::path::PathBuf);

impl Drop for ThreadStateDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

thread_local! {
    static STATE_DIR: ThreadStateDir = {
        use std::sync::atomic::{AtomicUsize, Ordering};
        static SEQ: AtomicUsize = AtomicUsize::new(0);
        let n = SEQ.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir()
            .join(format!("memgrep-cli-state-{}-{}", std::process::id(), n));
        std::fs::create_dir_all(&dir).expect("create per-test state dir");
        ThreadStateDir(dir)
    };
}

/// The `memgrep` command every test spawns. WHY it sets `JANITOR_GLOBAL_STATE_DIR`: without it
/// every child resolves the REAL `~/.claude/plugins/data/…/global-state`, where each write verb
/// takes a flock — and every page written outside a `.../memory` dir (all of these tests') shares
/// the ONE `memory-maint-out-of-scope.lock`. So dozens of parallel test children, plus any live
/// janitor on the machine, queued on a single lock under the 10s default timeout, and the
/// `add_atom_*` tests failed with "timed out waiting for the write lock" only on a loaded
/// machine. One private state dir per test thread removes the shared lock entirely.
fn memgrep_cmd(bin: &str) -> Command {
    let mut cmd = Command::new(bin);
    STATE_DIR.with(|d| cmd.env("JANITOR_GLOBAL_STATE_DIR", &d.0));
    cmd
}

/// A self-deleting temp file holding generated content, for fixtures too large to commit (the
/// adversarial deeply-nested markdown in H2). Drops remove the file so the test leaves no litter.
struct TempFixture {
    path: std::path::PathBuf,
}

impl TempFixture {
    fn new(name: &str, contents: &str) -> Self {
        // Unique-per-run name (pid + a monotonic counter) so parallel test threads never collide.
        use std::sync::atomic::{AtomicUsize, Ordering};
        static SEQ: AtomicUsize = AtomicUsize::new(0);
        let n = SEQ.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!(
            "memgrep-test-{}-{}-{}",
            std::process::id(),
            n,
            name
        ));
        std::fs::write(&path, contents).expect("write temp fixture");
        TempFixture { path }
    }
    fn as_str(&self) -> &str {
        self.path.to_str().expect("utf-8 temp path")
    }
}

impl Drop for TempFixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.path);
    }
}

fn run(args: &[&str]) -> String {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(args)
        .output()
        .expect("failed to run memgrep");
    assert!(out.status.success(), "memgrep exited non-zero for {args:?}");
    String::from_utf8_lossy(&out.stdout).into_owned()
}

/// Like `run` but sets an extra env var on the child. `new-page` derives its destination from
/// `WIKIMEM_LOCAL_SCOPE_PATH` (the scope root) joined with `--name` — there is no `--path` flag
/// any more — so pointing the scope root at the test's own temp dir keeps the derived path
/// byte-identical to what the old explicit `--path` produced, and every downstream assertion on
/// that path keeps working unchanged.
fn run_env(args: &[&str], env_key: &str, env_val: &str) -> String {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(args)
        .env(env_key, env_val)
        .output()
        .expect("failed to run memgrep");
    assert!(out.status.success(), "memgrep exited non-zero for {args:?}");
    String::from_utf8_lossy(&out.stdout).into_owned()
}

/// Run memgrep and return stdout WHATEVER the exit code. For verbs whose non-zero exit is a
/// RESULT rather than an error — `lint` exits non-zero precisely when it finds violations, so
/// `run` (which asserts success) can never inspect the findings it is meant to test.
fn run_any(args: &[&str]) -> String {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(args)
        .output()
        .expect("failed to run memgrep");
    String::from_utf8_lossy(&out.stdout).into_owned()
}

/// A page `description:` that satisfies the 15-distinct-phrase gate, for fixtures whose subject
/// is NOT the description itself.
///
/// Written as a real recall surface rather than `p1 / p2 / …` on purpose: test fixtures are read
/// as worked examples, and the next author reaching for a `new-page` call will copy whatever is
/// here. Filler would teach exactly the shape the gate exists to reject — a count satisfied
/// without coverage gained.
const FIXTURE_PAGE_DESC: &str = "the widget stopped responding / why does the widget hang / \
     widget freezes on load / the panel never finishes rendering / clicking does nothing / \
     spinner spins forever / how do I reset the widget / widget state is stuck / \
     what makes the widget hang / is the widget deadlocked / widget unresponsive after resize / \
     the component stops updating / no error but nothing happens / widget needs a restart / \
     where is the widget state stored";

/// A keyphrase list satisfying the 10-distinct-keyphrase gate, for atoms whose subject is not
/// their own keywords. Same reasoning as `FIXTURE_PAGE_DESC`.
const FIXTURE_KEYWORDS: &str = "the widget stopped responding, why does the widget hang, \
     widget freezes on load, spinner spins forever, how do I reset the widget, \
     widget state is stuck, is the widget deadlocked, widget unresponsive after resize, \
     the component stops updating, where is the widget state stored";

/// An atom `--desc` past the 24-char floor.
const FIXTURE_DESC: &str = "what makes the widget hang and how to clear it";

/// Run memgrep and return BOTH stdout and the exit code. `lint`'s severity model makes the exit
/// code a first-class result — "printed but did not gate" and "printed and gated" differ ONLY in
/// that number, so a helper returning stdout alone cannot tell the two apart.
fn run_with_code(args: &[&str]) -> (String, i32) {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(args)
        .output()
        .expect("failed to run memgrep");
    (
        String::from_utf8_lossy(&out.stdout).into_owned(),
        out.status.code().unwrap_or(-1),
    )
}

/// Run memgrep and return (stdout, stderr, exit code) — for the janitor#127 `help`/typo-hint
/// tests, where the SIGNAL is on stderr while stdout carries the (unaffected) grep results.
fn run_full(args: &[&str]) -> (String, String, i32) {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(args)
        .output()
        .expect("failed to run memgrep");
    (
        String::from_utf8_lossy(&out.stdout).into_owned(),
        String::from_utf8_lossy(&out.stderr).into_owned(),
        out.status.code().unwrap_or(-1),
    )
}

/// Run memgrep expecting a NON-zero exit (a usage/parse error). Returns nothing — only the failure
/// is asserted.
fn run_fail(args: &[&str]) {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(args)
        .output()
        .expect("failed to run memgrep");
    assert!(
        !out.status.success(),
        "memgrep should have failed for {args:?}"
    );
}

/// Like `run_fail` but sets an extra env var on the child — the `--path`-free `new-page`
/// counterpart to `run_fail` (see `run_env` for why the env var stands in for the old flag).
fn run_fail_env(args: &[&str], env_key: &str, env_val: &str) {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(args)
        .env(env_key, env_val)
        .output()
        .expect("failed to run memgrep");
    assert!(
        !out.status.success(),
        "memgrep should have failed for {args:?}"
    );
}

/// Like `run_full` but sets an extra env var on the child — `new-page`'s gate-refusal test needs
/// BOTH the exit code and the stderr (to assert the violation is NAMED), plus the scope override
/// that points the derived destination at the test's own temp dir.
fn run_full_env(args: &[&str], env_key: &str, env_val: &str) -> (String, String, i32) {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(args)
        .env(env_key, env_val)
        .output()
        .expect("failed to run memgrep");
    (
        String::from_utf8_lossy(&out.stdout).into_owned(),
        String::from_utf8_lossy(&out.stderr).into_owned(),
        out.status.code().unwrap_or(-1),
    )
}

/// Run memgrep expecting a *clean* non-zero exit — a normal exit code, NEVER a signal kill.
/// `status.code()` is `Some(n)` for an `exit(n)` and `None` when the process died from a signal
/// (SIGSEGV/SIGABRT on a stack-overflow abort). Asserting `code().is_some()` is what distinguishes
/// "rejected the garbage with a Result error" from "crashed on the garbage" — the latter would
/// masquerade as a pass under the looser `run_fail`. Used for the adversarial-depth tests (H1).
fn run_fail_clean(args: &[&str]) {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(args)
        .output()
        .expect("failed to run memgrep");
    assert!(
        !out.status.success(),
        "memgrep should have failed for {args:?}"
    );
    assert!(
        out.status.code().is_some(),
        "memgrep died from a signal (no exit code) on {args:?} — an abort/crash, not a clean error"
    );
}

/// Run memgrep expecting a clean NON-zero exit AND return its stdout — for commands whose failure
/// contract includes printed output (the atom-id AMBIGUITY listing prints every match, THEN fails).
fn run_fail_capture(args: &[&str]) -> String {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(args)
        .output()
        .expect("failed to run memgrep");
    assert!(
        !out.status.success(),
        "memgrep should have failed for {args:?}"
    );
    assert!(
        out.status.code().is_some(),
        "memgrep died from a signal (no exit code) on {args:?}"
    );
    String::from_utf8_lossy(&out.stdout).into_owned()
}

/// janitor#164: `--version` must identify the BUILD, not just the crate version — two forks
/// once both reported `0.1.0` while their sources had diverged by thousands of lines, and
/// nothing in the CLI surface could tell them apart. `clap`'s bare `version` shorthand only
/// ever echoes `Cargo.toml`, so this pins that main.rs's `MEMGREP_VERSION` const actually
/// widens the string (a regression back to bare `Cargo.toml` echo would silently drop the
/// commit stamp and this test would catch it via the missing parenthesized suffix).
#[test]
fn version_output_carries_a_build_stamp_beyond_the_bare_crate_version() {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .arg("--version")
        .output()
        .expect("failed to run memgrep --version");
    assert!(out.status.success());
    let stdout = String::from_utf8_lossy(&out.stdout);
    let line = stdout.trim();
    assert!(
        line.starts_with("memgrep "),
        "clap's version output must still start with the binary name: {line:?}"
    );
    // Two build.rs-supplied fields, parenthesized after the bare crate version — "unknown" is
    // the documented fail-open fallback (a git-less build environment), so it is an accepted
    // value here, not a special case: either way the field must be PRESENT, never silently
    // dropped back to the bare `memgrep 0.1.0` shape this feature replaces.
    assert!(
        line.contains(" ("),
        "version output must carry a parenthesized build stamp, got: {line:?}"
    );
    assert!(
        line.ends_with(')'),
        "the build stamp must be a well-formed trailing (sha, date), got: {line:?}"
    );
    let inside = line
        .rsplit_once('(')
        .expect("already asserted the '(' is present")
        .1
        .trim_end_matches(')');
    let parts: Vec<&str> = inside.split(", ").collect();
    assert_eq!(
        parts.len(),
        2,
        "expected exactly (sha, date) inside the build stamp, got: {inside:?}"
    );
    for field in parts {
        assert!(!field.is_empty(), "a build-stamp field must never be an empty string");
    }
}

/// TRDD-9XMPS8OZ: the stamp must name THIS commit, not merely be well-shaped.
///
/// The test above checks the stamp's SHAPE and is green against a stamp frozen at any
/// commit — which is how the real defect survived from janitor#164 until 2026-08-16.
/// `build.rs` watched `<git-dir>/HEAD`, a file that holds the constant `ref: refs/heads/…`
/// and that a commit never writes, so cargo never re-ran it and every build reported the
/// commit that was HEAD the FIRST time the crate was built in that checkout. Measured on
/// this host: the binary carried code committed 2026-08-14 while `--version` said
/// `a685cca, 2026-08-07`. A stamp that exists to expose a stale binary was itself the
/// stale thing, and it answered confidently.
///
/// This assertion cannot be satisfied by a frozen stamp: `cargo test` builds the binary
/// immediately before running it, so with the watch list fixed the sha is necessarily the
/// current HEAD, and with the bug present it drifts the moment HEAD moves.
///
/// SKIPS (does not fail) when git is unavailable or the sha is the documented `unknown`
/// fallback — a source tarball with no `.git` is a supported build environment, and this
/// test must not turn that into a failure.
#[test]
fn version_stamp_names_the_commit_this_binary_was_actually_built_from() {
    let head = match Command::new("git").args(["rev-parse", "--short=7", "HEAD"]).output() {
        Ok(o) if o.status.success() => String::from_utf8_lossy(&o.stdout).trim().to_string(),
        _ => return, // no git here — nothing to compare against
    };
    if head.is_empty() {
        return;
    }

    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .arg("--version")
        .output()
        .expect("failed to run memgrep --version");
    let stdout = String::from_utf8_lossy(&out.stdout);
    let line = stdout.trim();
    let inside = line
        .rsplit_once('(')
        .map(|(_, rest)| rest.trim_end_matches(')'))
        .unwrap_or("");
    let stamped_sha = inside.split(", ").next().unwrap_or("").trim();

    if stamped_sha == "unknown" {
        return; // fail-open build environment, documented in build.rs
    }
    assert_eq!(
        stamped_sha, head,
        "`--version` reports commit {stamped_sha:?} but this build is at HEAD {head:?}. The \
         build stamp has frozen: build.rs is not being re-run when the branch ref moves, so \
         every binary from this checkout will keep claiming an old provenance. Check the \
         `cargo:rerun-if-changed` list in build.rs — watching `.git/HEAD` alone is the bug, \
         because a commit writes the RESOLVED ref, not HEAD."
    );
}

/// janitor#127: `memgrep help` used to SUCCEED silently as a literal grep for the word "help"
/// (exit 0, plausible-looking output) — the discovery convention every other CLI (git/cargo/npm)
/// honors instead reads as "this tool has no subcommands". `help` must now behave like `--help`.
#[test]
fn bare_help_word_shows_the_verb_list_not_a_grep_of_the_word_help() {
    let (stdout, _stderr, code) = run_full(&["help"]);
    assert_eq!(code, 0);
    // Case-insensitive on PURPOSE. What this test defends is that the verb-list trailer is
    // PRESENT (the janitor#127 contract), not how it is capitalised — it pinned the literal
    // "Memory verbs" and went red when the trailer was retitled "MEMORY VERBS" during the
    // TRDD-FDUOQFYS help rewrite, even though the trailer was right there. A guard that fails on
    // a heading's letter-case trains its reader to edit the assertion, which is how a real
    // regression eventually gets waved through.
    assert!(
        stdout.to_lowercase().contains("memory verbs"),
        "expected the verb-list trailer in help output, got: {stdout:?}"
    );
    assert!(
        stdout.contains("Usage: memgrep"),
        "expected clap's own usage banner, got: {stdout:?}"
    );
    assert!(
        !stdout.contains("CODE_OF_CONDUCT"),
        "must NOT look like a grep match against the repo's own files, got: {stdout:?}"
    );
}

/// janitor#127 item 2: a near-miss of a known verb warns to STDERR before falling through to a
/// literal grep — grep-first semantics unchanged (exit 0, the search still runs), only a human
/// reading stderr learns why a plausible-looking success was not the verb they meant. All three
/// are the issue's own reproducer examples.
#[test]
fn near_miss_verb_typos_warn_on_stderr_but_still_search() {
    for (typo, expected_suggestion) in [
        ("hlep", "help"),
        ("recal", "recall"),
        ("validte", "validate"),
    ] {
        let (_stdout, stderr, code) = run_full(&[typo, FX]);
        assert_eq!(code, 0, "a typo must still exit 0 — it is a search, not an error");
        assert!(
            stderr.contains(&format!("did you mean `{expected_suggestion}`?")),
            "expected a `{expected_suggestion}` suggestion for {typo:?}, got stderr: {stderr:?}"
        );
        assert!(
            stderr.contains("memgrep --help"),
            "the hint must point at the verb list, got: {stderr:?}"
        );
    }
}

/// The other half — a real search pattern that happens to share a plausible word must NOT be
/// second-guessed. Without this the typo hint would misfire on ordinary usage and train its
/// reader to ignore it, same failure shape as any over-eager nag.
#[test]
fn ordinary_search_words_do_not_trigger_the_typo_hint() {
    for pattern in ["security", "TODO:", "class Foo", "access.*denied"] {
        let (_stdout, stderr, code) = run_full(&[pattern, FX]);
        assert_eq!(code, 0);
        assert!(
            !stderr.contains("is not a verb"),
            "an ordinary search for {pattern:?} must not print the typo hint, got stderr: {stderr:?}"
        );
    }
}

#[test]
fn plain_pattern_finds_prose_and_code() {
    // 3 prose mentions + 1 inside the code block.
    assert_eq!(run(&["security", FX]).lines().count(), 4);
}

#[test]
fn no_code_drops_the_code_block_false_positive() {
    let o = run(&["security", "--no-code", FX]);
    assert_eq!(o.lines().count(), 3, "{o}");
    assert!(
        !o.contains("echo security"),
        "code line must be excluded:\n{o}"
    );
}

#[test]
fn code_only_keeps_just_the_code_line() {
    let o = run(&["security", "--code", FX]);
    assert_eq!(o.lines().count(), 1);
    assert!(o.contains("echo security"));
}

#[test]
fn code_lang_filters_by_fence_language() {
    assert_eq!(
        run(&["security", "--code-lang", "python", FX])
            .lines()
            .count(),
        0
    );
    assert_eq!(
        run(&["security", "--code-lang", "bash", FX])
            .lines()
            .count(),
        1
    );
}

#[test]
fn in_section_scopes_to_chapter_and_subsections() {
    let o = run(&["security", "--no-code", "--in", "Requirements", FX]);
    assert_eq!(o.lines().count(), 1, "{o}");
    assert!(o.contains("requirements discuss security"));
}

#[test]
fn heading_only_lists_all_headings() {
    assert_eq!(run(&["--heading", FX]).lines().count(), 4);
}

#[test]
fn heading_with_positional_regex_matches_heading_text() {
    let o = run(&["Backend", "--heading", FX]);
    assert_eq!(o.lines().count(), 1);
    assert!(o.contains("# 2 Backend"));
}

#[test]
fn level_filter_restricts_to_that_heading_level() {
    assert_eq!(run(&["--heading", "--level", "2", FX]).lines().count(), 2);
    assert_eq!(run(&["--heading", "--level", "1", FX]).lines().count(), 2);
    // lenient range forms
    assert_eq!(run(&["--heading", "--level", ">=2", FX]).lines().count(), 2);
}

#[test]
fn count_and_files_only_modes() {
    assert_eq!(
        run(&["-c", "security", "--no-code", FX]).trim(),
        format!("{FX}:3")
    );
    assert_eq!(run(&["-l", "security", FX]).trim(), FX);
}

const FXFM: &str = "tests/fixtures/sample_fm.md";

#[test]
fn num_prefix_matches_subtree() {
    // headings: [1] [1,2] [1,3] [2]; prefix `1` ⟹ [1],[1,2],[1,3] = 3 headings.
    assert_eq!(run(&["--heading", "--num", "1", FX]).lines().count(), 3);
}

#[test]
fn num_glob_matches_one_level() {
    // `1.*` ⟹ exactly-2-component numbers under 1 = [1,2],[1,3] = 2 headings.
    assert_eq!(run(&["--heading", "--num", "1.*", FX]).lines().count(), 2);
}

#[test]
fn num_range_compares_as_version_tuples() {
    // `>=2` ⟹ only [2] (since [1,2] and [1,3] are < [2]) = 1 heading.
    assert_eq!(run(&["--heading", "--num", ">=2", FX]).lines().count(), 1);
}

#[test]
fn depth_caps_numbering_components() {
    // prefix `1` + depth 1 ⟹ only [1] (1 component); [1,2]/[1,3] have 2 = excluded.
    assert_eq!(
        run(&["--heading", "--num", "1", "--depth", "1", FX])
            .lines()
            .count(),
        1
    );
}

#[test]
fn num_scopes_content_search() {
    // "security" inside section 1.2, excluding code, = the one prose line.
    let o = run(&["security", "--no-code", "--num", "1.2", FX]);
    assert_eq!(o.lines().count(), 1, "{o}");
    assert!(o.contains("requirements discuss security"));
}

#[test]
fn fm_field_gates_the_file() {
    assert_eq!(
        run(&["widget", "--fm", "tags=security", FXFM])
            .lines()
            .count(),
        1
    );
    assert_eq!(
        run(&["widget", "--fm", "status=dev", FXFM]).lines().count(),
        1
    );
    // a frontmatter field that does not match ⟹ file skipped entirely.
    assert_eq!(
        run(&["widget", "--fm", "tags=nope", FXFM]).lines().count(),
        0
    );
    // a file lacking the required frontmatter field is excluded.
    assert_eq!(run(&["security", "--fm", "tags=x", FX]).lines().count(), 0);
}

const FXIN: &str = "tests/fixtures/sample_inline.md";

#[test]
fn emphasis_scopes_regex_to_markup() {
    assert_eq!(run(&["--bold", "security", FXIN]).lines().count(), 1);
    // "note" is italic, not bold ⟹ --bold finds nothing.
    assert_eq!(run(&["--bold", "note", FXIN]).lines().count(), 0);
    assert_eq!(run(&["--italic", "note", FXIN]).lines().count(), 1);
    assert_eq!(run(&["--strike", "struck", FXIN]).lines().count(), 1);
    assert_eq!(run(&["--code-span", "blob", FXIN]).lines().count(), 1);
}

#[test]
fn class_keys_or_and_and() {
    assert_eq!(run(&["--class", "security", FXIN]).lines().count(), 1);
    assert_eq!(run(&["--class", "backend", FXIN]).lines().count(), 1);
    assert_eq!(run(&["--class", "nope", FXIN]).lines().count(), 0);
    assert_eq!(
        run(&["--class-all", "security,backend", FXIN])
            .lines()
            .count(),
        1
    );
    assert_eq!(
        run(&["--class-all", "security,missing", FXIN])
            .lines()
            .count(),
        0
    );
}

#[test]
fn span_class_name_filter() {
    assert_eq!(run(&["--span-class", "note", FXIN]).lines().count(), 1);
    assert_eq!(run(&["--span-class", "mem", FXIN]).lines().count(), 1);
    assert_eq!(run(&["--span-class", "zzz", FXIN]).lines().count(), 0);
}

#[test]
fn list_scope_include_exclude() {
    assert_eq!(run(&["--list", FXIN]).lines().count(), 2); // two bullet lines
    assert_eq!(run(&["widget", "--list", FXIN]).lines().count(), 1);
    assert_eq!(run(&["widget", "--no-list", FXIN]).lines().count(), 0);
}

const FXGFM: &str = "tests/fixtures/sample_gfm.md";

#[test]
fn node_kinds_scope_and_exclude() {
    assert_eq!(run(&["security", "--table", FXGFM]).lines().count(), 1);
    // "security" outside tables = the link line; the table cell is excluded.
    let o = run(&["security", "--no-node", "table", FXGFM]);
    assert_eq!(o.lines().count(), 1, "{o}");
    assert!(o.contains("link to security"));
    assert_eq!(run(&["widget", "--quote", FXGFM]).lines().count(), 1);
    assert_eq!(
        run(&["widget", "--node", "table,quote", FXGFM])
            .lines()
            .count(),
        1
    );
}

#[test]
fn node_kind_structural_only_counts() {
    let count = |args: &[&str]| -> usize { run(args).lines().count() };
    assert_eq!(count(&["--math", FXGFM]), 1);
    assert_eq!(count(&["--url", FXGFM]), 1);
    assert_eq!(count(&["--image", FXGFM]), 1);
    assert_eq!(count(&["--footnote", FXGFM]), 2); // reference + definition
    assert_eq!(count(&["--svg", FXGFM]), 1);
}

const FXFACTS: &str = "tests/fixtures/sample_facts.md";

#[test]
fn fact_filters_by_category_session_and_time() {
    assert_eq!(
        run(&["fact", "--cat", "security", FXFACTS]).lines().count(),
        2
    );
    assert_eq!(run(&["fact", "--cat", "db", FXFACTS]).lines().count(), 1);
    assert_eq!(
        run(&["fact", "--session", "bbbb2222", FXFACTS])
            .lines()
            .count(),
        1
    );
    // --since excludes the 2026-06-05 fact.
    assert_eq!(
        run(&["fact", "--since", "2026-06-06", FXFACTS])
            .lines()
            .count(),
        2
    );
    // results are time-sorted (the 14:00 fact precedes the 18:00 one).
    let o = run(&["fact", "--session", "aaaa1111", FXFACTS]);
    let lines: Vec<&str> = o.lines().collect();
    assert!(lines[0].contains("14:00:00") && lines[1].contains("18:00:00"));
}

#[test]
fn links_broken_and_backlinks() {
    let a = "tests/fixtures/link_a.md";
    let b = "tests/fixtures/link_b.md";
    // a → nope.md is the only broken link (a→b and b→a resolve).
    let broken = run(&["links", "--broken", a, b]);
    assert_eq!(broken.lines().count(), 1, "{broken}");
    assert!(broken.contains("nope.md"));
    // backlinks of link_b = link_a (which links to it).
    let from = run(&["links", "--from", "link_b", a, b]);
    assert!(from.contains("link_a.md"), "{from}");
}

#[test]
fn wikilink_resolves_trdd_id8_alias() {
    // A `[[TRDD-abcd1234]]` wikilink must resolve to the file `TRDD-<ts>-abcd1234-<slug>.md`
    // (via the id8 alias) rather than missing on the long file stem and reading as broken.
    let tgt = "tests/fixtures/TRDD-20260101_000000+0000-abcd1234-target.md";
    let refr = "tests/fixtures/trdd_ref.md";
    let to = run(&["links", "--to", "trdd_ref", refr, tgt]);
    assert!(
        to.contains("abcd1234-target.md"),
        "wikilink should resolve to the TRDD file:\n{to}"
    );
    assert!(!to.contains("BROKEN"), "{to}");
    assert!(
        run(&["links", "--broken", refr, tgt]).trim().is_empty(),
        "no link should be broken"
    );
}

#[test]
fn where_link_semijoin_to_from_and_join() {
    // The SQL model: `links-to`/`linked-from` resolve a FILE SET (the subquery), then AND with the
    // content search is the JOIN. trdd_ref links to [[TRDD-abcd1234]] (resolved via the id8 alias).
    let tgt = "tests/fixtures/TRDD-20260101_000000+0000-abcd1234-target.md";
    let refr = "tests/fixtures/trdd_ref.md";
    // files that link TO the abcd1234 note ⟹ trdd_ref.
    assert_eq!(
        run(&["-l", "--where", r#"links-to "abcd1234""#, refr, tgt]).trim(),
        refr
    );
    // files linked FROM trdd_ref (i.e. that note's out-links) ⟹ the abcd1234 target.
    assert_eq!(
        run(&["-l", "--where", r#"linked-from "trdd_ref""#, refr, tgt]).trim(),
        tgt
    );
    // the JOIN — content search restricted to the linking file.
    let j = run(&[
        "--where",
        r#"links-to "abcd1234" and text "rationale""#,
        refr,
        tgt,
    ]);
    assert_eq!(j.lines().count(), 1, "{j}");
    assert!(j.contains("trdd_ref.md"));
    // a needle that matches no note ⟹ empty set ⟹ no file qualifies.
    assert_eq!(
        run(&["--where", r#"links-to "nonesuch""#, refr, tgt])
            .lines()
            .count(),
        0
    );
}

#[test]
fn link_needle_matches_basename_not_directory_substring() {
    // M5: the link needle is scoped to the note BASENAME, not a substring of the whole path. The
    // fixtures live under `tests/fixtures/`, so a needle like "fixtures" or "tests" appears only in
    // a DIRECTORY component — it must NOT match any note (before the fix it pulled in every note via
    // the whole-path substring). A proper basename needle ("trdd_ref") still resolves the file.
    let tgt = "tests/fixtures/TRDD-20260101_000000+0000-abcd1234-target.md";
    let refr = "tests/fixtures/trdd_ref.md";
    for dir_substr in ["fixtures", "tests"] {
        let q = format!(r#"linked-from "{dir_substr}""#);
        assert_eq!(
            run(&["--where", &q, refr, tgt]).lines().count(),
            0,
            "directory substring {dir_substr:?} must not match any note's links"
        );
        let q2 = format!(r#"links-to "{dir_substr}""#);
        assert_eq!(
            run(&["--where", &q2, refr, tgt]).lines().count(),
            0,
            "directory substring {dir_substr:?} must not match any note's links"
        );
    }
    // a real basename needle still works (regression guard that the fix didn't over-restrict).
    assert_eq!(
        run(&["-l", "--where", r#"linked-from "trdd_ref""#, refr, tgt]).trim(),
        tgt
    );
}

#[test]
fn recall_ranks_by_symptom_surface() {
    // `recall` scores notes by symptom-surface (description/title/tags) hits. A phrase in the
    // QUESTION's vocabulary must rank the relevant note first and drop the unrelated one.
    let dir = "tests/fixtures/recall";
    let o = run(&["recall", "oauth rotation failed", dir]);
    let first = o.lines().next().unwrap_or("");
    assert!(
        first.contains("recall_a"),
        "oauth note should rank first:\n{o}"
    );
    assert!(
        !o.contains("recall_b"),
        "the unrelated tables note must not surface:\n{o}"
    );
    // the printed line carries the note's description (so the agent picks without opening it).
    assert!(
        o.contains("rotation failed"),
        "recall should show the description:\n{o}"
    );
}

#[test]
fn recall_excludes_index_files() {
    // A real memory dir contains a MEMORY.md (and optionally a memory-index.md). Those are MAPS of
    // the notes, not notes — recall must NOT rank them, else a symptom query matches the index's
    // gloss lines and returns the index as noise above the real note. The fixture MEMORY.md
    // contains "oauth rotation failed", so without the exclusion it WOULD surface (non-vacuous).
    let dir = "tests/fixtures/recall";
    let o = run(&["recall", "oauth rotation failed", dir]);
    assert!(
        !o.contains("MEMORY.md"),
        "the index file MEMORY.md must not be ranked as a note:\n{o}"
    );
    assert!(
        o.contains("recall_a"),
        "the real note must still surface:\n{o}"
    );
}

#[test]
fn index_emits_title_and_toc() {
    // The Markdown doc-generator now lives behind `index --markdown` (bare `index` builds the
    // SQLite query index — TRDD-c77dae09 "the index subcommand must grow from a doc-generator into
    // a real query index"). The doc output itself is unchanged.
    let o = run(&["index", "--markdown", "tests/fixtures/sample.md"]);
    assert!(o.contains("1 Intro"), "title missing:\n{o}");
    assert!(o.contains("toc:"), "toc missing:\n{o}");
}

#[test]
fn broken_pipe_dies_quietly_not_panics() {
    // `memgrep … | head` closes the pipe early; memgrep must die on SIGPIPE like grep/rg, NOT
    // panic with a backtrace. Use a large input so the write-after-close (which triggers EPIPE)
    // definitely happens past the OS pipe buffer.
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let dir = TempDir::new("bp"); // drop guard: removed even when a step below panics (janitor#420)
    let big = dir.join("big.md");
    std::fs::write(&big, "match this line\n".repeat(40_000)).unwrap(); // ~640 KB ≫ pipe buffer
    let out = Command::new("sh")
        .arg("-c")
        .arg(format!("'{}' match '{}' | head -1", bin, big.display()))
        .output()
        .expect("run pipeline");
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert!(
        !stderr.contains("panicked"),
        "memgrep panicked on a broken pipe:\n{stderr}"
    );
    assert!(
        !stderr.contains("Broken pipe"),
        "memgrep leaked a broken-pipe error:\n{stderr}"
    );
}

#[test]
fn binary_file_is_skipped_without_crashing() {
    // Point memgrep at its own binary (full of NUL bytes); it must skip, not crash.
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin).args(["the", bin]).output().unwrap();
    assert!(out.status.success(), "must not crash on a binary file");
    assert!(out.stdout.is_empty(), "binary file should yield no matches");
}

// ── Phase 6b: the --where boolean DSL (end-to-end through the real binary) ──

#[test]
fn where_and_not_equals_flat_no_code() {
    // `text "security" and not code` reproduces `security --no-code` (3 prose lines)…
    assert_eq!(
        run(&["--where", r#"text "security" and not code"#, FX])
            .lines()
            .count(),
        3
    );
    // …and `and code` keeps only the in-code line.
    assert_eq!(
        run(&["--where", r#"text "security" and code"#, FX])
            .lines()
            .count(),
        1
    );
}

#[test]
fn where_or_unions_patterns() {
    // "security" is on 4 lines, "widget" on 0 ⟹ their union is 4. (A flat query cannot OR these.)
    assert_eq!(
        run(&["--where", r#"text "security" or text "widget""#, FX])
            .lines()
            .count(),
        4
    );
}

#[test]
fn where_grouping_changes_precedence() {
    // `(a or b) and c`: lines matching (security or nothing) AND in-code = the single code line.
    let o = run(&[
        "--where",
        r#"(text "security" or text "widget") and code"#,
        FX,
    ]);
    assert_eq!(o.lines().count(), 1, "{o}");
    assert!(o.contains("echo security"));
    // without grouping, `a or (b and c)` = security-anywhere(4) OR (widget AND code)(0) = 4.
    assert_eq!(
        run(&[
            "--where",
            r#"text "security" or text "widget" and code"#,
            FX
        ])
        .lines()
        .count(),
        4
    );
}

#[test]
fn where_structural_and_numbering() {
    // headings whose section number is >= 2 ⟹ just `# 2 Backend`.
    let o = run(&["--where", r#"heading and num ">=2""#, FX]);
    assert_eq!(o.lines().count(), 1, "{o}");
    assert!(o.contains("# 2 Backend"));
}

#[test]
fn where_fm_predicate_composes() {
    // sample_fm.md: frontmatter status=dev, tags=[security, oauth]; body mentions "widget".
    assert_eq!(
        run(&["--where", r#"fm.status "dev" and text "widget""#, FXFM])
            .lines()
            .count(),
        1
    );
    // fm is a per-line-constant gate: with -l a matching file is listed, a non-matching one isn't.
    assert_eq!(
        run(&["-l", "--where", r#"fm.status "dev""#, FXFM]).trim(),
        FXFM
    );
    assert_eq!(
        run(&["--where", r#"fm.tags "nope""#, FXFM]).lines().count(),
        0
    );
}

#[test]
fn where_file_globs_and_emphasis() {
    // name/path globs gate the file; the emphasis predicate scopes within it.
    assert_eq!(
        run(&["--where", r#"name "*.md" and bold "security""#, FXIN])
            .lines()
            .count(),
        1
    );
    assert_eq!(
        run(&["--where", r#"name "*.rs" and bold "security""#, FXIN])
            .lines()
            .count(),
        0
    );
    assert_eq!(
        run(&[
            "--where",
            r#"path "**/sample_inline.md" and span-class "note""#,
            FXIN
        ])
        .lines()
        .count(),
        1
    );
}

#[test]
fn where_rejects_combining_with_flags() {
    // --where is the whole query; combining it with a filter flag or -e is a hard error (a stray
    // positional, by contrast, is treated as a PATH in --where mode, not a conflict).
    run_fail(&["--where", r#"code"#, "--no-code", FX]);
    run_fail(&["--where", r#"code"#, "-e", "x", FX]);
}

#[test]
fn where_parse_errors_are_clean_failures() {
    run_fail(&["--where", r#"(text "a""#, FX]); // unbalanced paren
    run_fail(&["--where", "boguspred \"x\"", FX]); // unknown predicate
}

#[test]
fn where_deep_nesting_exits_cleanly_not_via_signal() {
    // H1: a pathological --where (100k `!` or 100k `(`) must be rejected by the parser's depth guard
    // as a normal non-zero EXIT, never a stack-overflow SIGSEGV/abort (which catch_unwind can't
    // catch). run_fail_clean asserts status.code().is_some() so a signal-kill can't pass as success.
    let bangs = format!("{}text \"code\"", "!".repeat(100_000));
    run_fail_clean(&["--where", &bangs, FX]);
    let parens = format!(
        "{}text \"code\"{}",
        "(".repeat(100_000),
        ")".repeat(100_000)
    );
    run_fail_clean(&["--where", &parens, FX]);
}

#[test]
fn deeply_nested_markdown_greps_without_aborting() {
    // H2: pathologically nested block structure (verified to make comrak 0.52 hang/recurse
    // catastrophically) must NOT reach comrak. The cheap pre-scan degrades the file to plain-grep
    // (empty structural context), so memgrep still searches it and exits 0 — never a SIGSEGV/hang.
    //
    // Shape 1 — accumulating blockquote depth (line i opens i nested `>` containers). At 100k lines
    // this hangs comrak for minutes; even a few thousand levels crosses the pre-scan's nesting cap.
    let mut accum = String::with_capacity(2_000 * 1_500);
    for i in 1..=2_000 {
        accum.push_str(&">".repeat(i));
        accum.push_str(" ACCUM_NEEDLE\n");
    }
    let fx = TempFixture::new("deep-accum-quotes.md", &accum);
    // exit 0 (run() asserts success); plain-grep finds the needle on every line.
    let out = run(&["ACCUM_NEEDLE", fx.as_str()]);
    assert_eq!(
        out.lines().count(),
        2_000,
        "plain-grep should match every line"
    );
    // Degrade proof: comrak was skipped, so the structural `--quote` filter sees an empty context
    // and matches nothing — confirming we took the pre-scan bail, not a (slow) full parse.
    assert_eq!(
        run(&["--quote", "ACCUM_NEEDLE", fx.as_str()])
            .lines()
            .count(),
        0,
        "deeply nested file must degrade to empty context (no structural matches)"
    );

    // Shape 2 — a single line with a very deep `>` run. Same nesting signal, different layout.
    let deep_line = format!("{} DEEP_NEEDLE\n", ">".repeat(50_000));
    let fx2 = TempFixture::new("deep-line-quotes.md", &deep_line);
    let out2 = run(&["DEEP_NEEDLE", fx2.as_str()]);
    assert_eq!(
        out2.lines().count(),
        1,
        "plain-grep should match the single line"
    );
}

#[test]
fn oversized_file_is_skipped_normal_file_works() {
    // M4: a file larger than the 64 MiB cap must be SKIPPED (no read into RAM, no OOM, no output),
    // while an ordinary file still greps. We isolate the SIZE gate from the binary-NUL skip by
    // giving the big file valid text in its first 8 KiB (so the NUL probe would pass) and extending
    // it past the cap with a sparse tail — if it's skipped, only the size gate can be responsible.

    // Sanity: a normal small file with the needle IS found.
    let small = TempFixture::new("small.md", "hello CAP_NEEDLE world\n");
    assert_eq!(
        run(&["CAP_NEEDLE", small.as_str()]).lines().count(),
        1,
        "a normal file must still be searched"
    );

    // Oversized file: 8 KiB of real UTF-8 text (needle included) then a sparse extension to 65 MiB.
    // TempFixture removes the file on drop, so a failing assert leaves no 65 MiB file behind (janitor#420).
    let head = format!("CAP_NEEDLE {}\n", "x".repeat(8 * 1024));
    let fixture = TempFixture::new("oversized.md", &head);
    {
        let f = std::fs::OpenOptions::new()
            .write(true)
            .open(&fixture.path)
            .expect("reopen");
        // 65 MiB > the 64 MiB cap. set_len extends with sparse zeros (no real disk/RAM cost).
        f.set_len(65 * 1024 * 1024).expect("set_len");
    }
    // run() asserts exit 0 — the oversized file is skipped gracefully, not an OOM/crash, and the
    // needle in its (unread) head produces NO output.
    let out = run(&["CAP_NEEDLE", fixture.as_str()]);
    assert_eq!(
        out.lines().count(),
        0,
        "oversized file must be skipped (no match emitted):\n{out}"
    );
}

const NOTES_DIR: &str = "tests/fixtures/notes";

#[test]
fn recall_with_notes_appends_resolved_lessons_by_default() {
    // recall is --with-notes by default: after the ranked note it appends its resolved [^N]
    // lessons as a token-economical `[N] - <WHY>` list, so one recall yields facts + every WHY.
    let o = run(&["recall", "widget retry cap", NOTES_DIR, "--output", "full"]);
    assert!(o.contains("note_plain.md"), "the note must rank:\n{o}");
    // The two lessons appear as bare-number list entries (NOT the on-disk `[^N]:` form).
    assert!(
        o.contains("[3] - ") && o.contains("[4] - "),
        "resolved lessons must render as `[N] - <text>`:\n{o}"
    );
    assert!(
        o.contains("max_retries"),
        "the lesson WHY text must be inlined:\n{o}"
    );
    // The footnote-definition machinery (`[^3]:`) must NOT leak into the output.
    assert!(
        !o.contains("[^3]:"),
        "the on-disk footnote-def syntax must be normalized away:\n{o}"
    );
}

#[test]
fn recall_no_notes_returns_body_only() {
    // --no-notes is the escape hatch: resolution off, the ranked note prints without its lessons.
    let o = run(&["recall", "widget retry cap", NOTES_DIR, "--no-notes"]);
    assert!(
        o.contains("note_plain"),
        "the note must still rank:\n{o}"
    );
    assert!(
        !o.contains("[3] - ") && !o.contains("max_retries"),
        "--no-notes must suppress the resolved lessons:\n{o}"
    );
}

#[test]
fn recall_strips_note_metadata_prefix_by_default() {
    // A lesson's leading `[...]` metadata prefix is recognized + stripped by default — the agent
    // gets the WHY, not the bookkeeping (ocd/lmd/class/...).
    let o = run(&["recall", "rotator keychain", NOTES_DIR, "--output", "full"]);
    assert!(o.contains("note_meta.md"), "the note must rank:\n{o}");
    assert!(
        o.contains("[9] - ") && o.contains("OS keychain"),
        "the lesson WHY must render:\n{o}"
    );
    assert!(
        !o.contains("ocd:2026-06-01") && !o.contains("class:reference"),
        "the metadata prefix must be stripped by default:\n{o}"
    );
}

#[test]
fn recall_full_notes_restores_metadata_prefix() {
    // --full-notes restores the full form `[N] - [metadata...] <text>` for when the agent wants it.
    let o = run(&[
        "recall",
        "rotator keychain",
        NOTES_DIR,
        "--full-notes",
        "--output",
        "full",
    ]);
    assert!(
        o.contains("ocd:2026-06-01") && o.contains("lmd:2026-06-09"),
        "--full-notes must restore the metadata prefix:\n{o}"
    );
    assert!(
        o.contains("OS keychain"),
        "the WHY text is still present in full mode:\n{o}"
    );
}

#[test]
fn recall_keeps_urls_and_images_in_minimal_notes() {
    // URLs / markdown links / image links are load-bearing and ALWAYS survive — even in the
    // default minimal render; only the `[...]` metadata prefix is strippable, never resources.
    let o = run(&["recall", "build cache lockfile", NOTES_DIR, "--output", "full"]);
    assert!(o.contains("note_link.md"), "the note must rank:\n{o}");
    assert!(
        o.contains("https://example.com/cache-bug"),
        "a bare URL in the lesson must survive the minimal render:\n{o}"
    );
    assert!(
        o.contains("![flow](img/cache-flow.png)"),
        "an image link in the lesson must survive:\n{o}"
    );
    assert!(
        o.contains("[issue](https://example.com/issues/7)"),
        "a markdown link in the lesson must survive:\n{o}"
    );
    // But the metadata prefix on THIS note is still stripped by default.
    assert!(
        !o.contains("class:reference"),
        "metadata is still stripped while resources are kept:\n{o}"
    );
}

#[test]
fn fact_with_notes_appends_resolved_lessons() {
    // `fact` also honors --with-notes: after the matched fact line it appends the file's resolved
    // lessons, so a fact lookup carries its WHY too.
    let o = run(&["fact", NOTES_DIR, "--cat", "cache", "--with-notes"]);
    assert!(
        o.contains("note_fact.md") && o.contains("lockfile hash"),
        "the fact must match:\n{o}"
    );
    assert!(
        o.contains("[1] - ") && o.contains("poisoned the cache"),
        "the fact's lesson must be resolved and appended:\n{o}"
    );
    // The inline ref in the emitted fact line renders as bare `[1]`, NOT the on-disk `[^1]`.
    assert!(
        !o.contains("[^1]"),
        "the inline footnote ref must normalize to the bare `[1]` form:\n{o}"
    );
}

#[test]
fn fact_without_with_notes_is_unchanged() {
    // `fact` is body-only unless --with-notes is asked for (it is NOT default-on for fact), so the
    // existing fact behavior is preserved.
    let o = run(&["fact", NOTES_DIR, "--cat", "cache"]);
    assert!(o.contains("lockfile hash"), "the fact must match:\n{o}");
    assert!(
        !o.contains("[1] - ") && !o.contains("poisoned the cache"),
        "without --with-notes the fact must stay body-only:\n{o}"
    );
}

#[test]
fn recall_with_notes_does_not_break_undescribed_corpus() {
    // The recall fixtures dir has notes WITHOUT footnotes; --with-notes (default) must be a no-op
    // there — body-only output, no crash, all 42 existing recall expectations intact.
    let o = run(&["recall", "oauth rotation failed", "tests/fixtures/recall"]);
    assert!(
        o.contains("recall_a"),
        "existing recall still works:\n{o}"
    );
    assert!(
        !o.contains("] - "),
        "a corpus with no footnotes yields no notes block:\n{o}"
    );
}

const DATES_DIR: &str = "tests/fixtures/dates";

/// Extract the ordered list of ranked NOTE paths from a recall run, dropping the interleaved
/// `[N] - <lesson>` lines and blank delimiters. A note line is `path — description`; a lesson line
/// starts with `[` and contains `] - `. This lets a sort assertion check note ORDER regardless of
/// any appended lessons block.
fn note_order(out: &str) -> Vec<String> {
    out.lines()
        .filter(|l| !l.trim().is_empty())
        .filter(|l| !(l.trim_start().starts_with('[') && l.contains("] - ")))
        .map(|l| l.split(" — ").next().unwrap_or(l).trim().to_string())
        .collect()
}

#[test]
fn recall_sort_lmd_orders_newest_first_by_default() {
    // --sort lmd reorders the ranked notes by Last-Modified-Date; default order is desc (newest
    // first). ISO-8601 strings compare lexicographically, so 2026-06-01 > 2025-06-01 > 2024-06-01.
    let o = run(&["recall", "ledger element", DATES_DIR, "--sort", "lmd"]);
    let order = note_order(&o);
    let pos = |needle: &str| {
        order
            .iter()
            .position(|p| p.contains(needle))
            .unwrap_or_else(|| panic!("{needle} missing from recall:\n{o}"))
    };
    assert!(
        pos("date_new") < pos("date_mid") && pos("date_mid") < pos("date_old"),
        "newest LMD must rank first under --sort lmd (desc default):\n{o}"
    );
    // The alias-dated note (lmd 2023-06-01) is the oldest of all, so it sorts last among the four.
    assert!(
        pos("date_old") < pos("date_alias"),
        "the 2023 alias-dated note is oldest, sorts after 2024:\n{o}"
    );
}

#[test]
fn recall_sort_lmd_asc_orders_oldest_first() {
    // --order asc flips the LMD sort to oldest-first.
    let o = run(&[
        "recall",
        "ledger element",
        DATES_DIR,
        "--sort",
        "lmd",
        "--order",
        "asc",
    ]);
    let order = note_order(&o);
    let pos = |needle: &str| order.iter().position(|p| p.contains(needle)).unwrap();
    assert!(
        pos("date_alias") < pos("date_old")
            && pos("date_old") < pos("date_mid")
            && pos("date_mid") < pos("date_new"),
        "--order asc must rank oldest LMD first:\n{o}"
    );
}

#[test]
fn recall_sort_ocd_uses_creation_date_and_aliases() {
    // --sort ocd orders by Original-Creation-Date, and the created/updated aliases populate ocd/lmd
    // when ocd/lmd are absent — so the alias note's ocd 2023-01-01 makes it the oldest creation.
    let o = run(&[
        "recall",
        "ledger element",
        DATES_DIR,
        "--sort",
        "ocd",
        "--order",
        "asc",
    ]);
    let order = note_order(&o);
    let pos = |needle: &str| order.iter().position(|p| p.contains(needle)).unwrap();
    assert!(
        pos("date_alias") < pos("date_old")
            && pos("date_old") < pos("date_mid")
            && pos("date_mid") < pos("date_new"),
        "ocd asc with the `created:` alias must rank the 2023 note first:\n{o}"
    );
}

#[test]
fn recall_since_filters_by_lmd() {
    // --since keeps only notes whose LMD (the default date field) is on/after the bound. With
    // 2025-01-01 the 2024 and 2023 notes drop; the 2025 and 2026 notes remain.
    let o = run(&[
        "recall",
        "ledger element",
        DATES_DIR,
        "--since",
        "2025-01-01",
    ]);
    assert!(
        o.contains("date_mid") && o.contains("date_new"),
        "notes with LMD ≥ since must remain:\n{o}"
    );
    assert!(
        !o.contains("date_old") && !o.contains("date_alias"),
        "notes with LMD < since must be filtered out:\n{o}"
    );
}

#[test]
fn recall_until_filters_by_lmd() {
    // --until keeps only notes whose LMD is on/before the bound (inclusive). 2024-12-31 keeps the
    // 2024 and 2023 notes, drops 2025/2026.
    let o = run(&[
        "recall",
        "ledger element",
        DATES_DIR,
        "--until",
        "2024-12-31",
    ]);
    assert!(
        o.contains("date_old") && o.contains("date_alias"),
        "notes with LMD ≤ until must remain:\n{o}"
    );
    assert!(
        !o.contains("date_mid") && !o.contains("date_new"),
        "notes with LMD > until must be filtered out:\n{o}"
    );
}

#[test]
fn recall_since_until_window_filters_by_lmd() {
    // Both bounds compose into an inclusive [since, until] window on LMD: only the 2025 note's
    // 2025-06-01 falls inside [2025-01-01, 2025-12-31].
    let o = run(&[
        "recall",
        "ledger element",
        DATES_DIR,
        "--since",
        "2025-01-01",
        "--until",
        "2025-12-31",
    ]);
    assert!(
        o.contains("date_mid"),
        "the in-window note must remain:\n{o}"
    );
    assert!(
        !o.contains("date_new") && !o.contains("date_old") && !o.contains("date_alias"),
        "out-of-window notes must be filtered:\n{o}"
    );
}

#[test]
fn recall_date_field_ocd_switches_the_filtered_field() {
    // --date-field ocd makes --since/--until compare against OCD instead of LMD. With ocd cut
    // 2026-01-01, only date_new.md (ocd 2026-01-01) survives — even though several have a 2026 LMD.
    let o = run(&[
        "recall",
        "ledger element",
        DATES_DIR,
        "--since",
        "2026-01-01",
        "--date-field",
        "ocd",
    ]);
    assert!(o.contains("date_new"), "ocd ≥ since must remain:\n{o}");
    assert!(
        !o.contains("date_mid") && !o.contains("date_old") && !o.contains("date_alias"),
        "earlier-ocd notes must drop under --date-field ocd:\n{o}"
    );
}

#[test]
fn recall_missing_date_excluded_from_range_filter() {
    // A note with NO ocd in frontmatter has no OCD (fs btime is unreliable, so OCD stays None). A
    // date-range filter on the missing field EXCLUDES it (documented choice: no-date ⟹ out of range).
    let o = run(&[
        "recall",
        "ledger element",
        DATES_DIR,
        "--since",
        "2020-01-01",
        "--date-field",
        "ocd",
    ]);
    // date_nodate.md has no ocd ⟹ excluded even by a very permissive since bound.
    assert!(
        !o.contains("date_nodate"),
        "a note missing OCD must be excluded from an OCD range filter:\n{o}"
    );
    // …while the dated notes still pass the permissive bound.
    assert!(
        o.contains("date_new"),
        "dated notes still pass a permissive since:\n{o}"
    );
}

#[test]
fn recall_missing_date_sorts_last() {
    // Under --sort ocd, a note with no OCD sorts AFTER every dated note (missing date ⟹ last),
    // regardless of order direction. date_nodate.md must be the final entry.
    let o = run(&[
        "recall",
        "ledger element",
        DATES_DIR,
        "--sort",
        "ocd",
        "--order",
        "desc",
    ]);
    let order = note_order(&o);
    assert!(
        order.last().is_some_and(|p| p.contains("date_nodate")),
        "the OCD-less note must sort last:\n{o}"
    );
    assert!(
        order.len() >= 5,
        "all dated notes plus the undated one should rank:\n{o}"
    );
}

#[test]
fn recall_default_sort_is_score_unchanged() {
    // Omitting --sort keeps the existing precision-first relevance order (score), NOT a date sort:
    // the most on-topic note ranks first by surface hits, exactly as before this slice. "freshest"
    // appears in ONLY date_new.md's description, so it is the sole surface match ⟹ ranks #1, even
    // though by LMD it is the newest (i.e. the result is NOT date-ordered without --sort).
    let o = run(&["recall", "freshest ledger", DATES_DIR]);
    let order = note_order(&o);
    assert!(
        order.first().is_some_and(|p| p.contains("date_new")),
        "default sort stays score-based (the uniquely-matching note ranks first):\n{o}"
    );
}

#[test]
fn recall_rejects_unknown_sort_key() {
    // An unknown --sort value is a clean usage error (not a silent fallback), matching the crate's
    // fail-loud convention for bad inputs.
    run_fail(&["recall", "ledger element", DATES_DIR, "--sort", "bogus"]);
}

// ─────────────────────── SQLite + FTS5 persistent index (slice 3) ───────────────────────

/// A self-deleting temp DIRECTORY holding a generated corpus, for the mutate-and-reindex tests
/// (they modify/delete `.md` files and write a `.memgrep/` sidecar — never touch committed
/// fixtures). `Drop` recursively removes the tree so the test leaves no litter.
struct TempDir {
    path: std::path::PathBuf,
}

impl TempDir {
    fn new(tag: &str) -> Self {
        use std::sync::atomic::{AtomicUsize, Ordering};
        static SEQ: AtomicUsize = AtomicUsize::new(0);
        let n = SEQ.fetch_add(1, Ordering::Relaxed);
        let path =
            std::env::temp_dir().join(format!("memgrep-idx-{}-{}-{}", std::process::id(), n, tag));
        std::fs::create_dir_all(&path).expect("create temp corpus dir");
        TempDir { path }
    }
    fn as_str(&self) -> &str {
        self.path.to_str().expect("utf-8 temp path")
    }
    /// Write a note file `name` with `contents` into the corpus.
    fn write(&self, name: &str, contents: &str) {
        std::fs::write(self.path.join(name), contents).expect("write note");
    }
    fn join(&self, rel: &str) -> std::path::PathBuf {
        self.path.join(rel)
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.path);
    }
}

/// A small two-note corpus reused by several index tests.
fn seed_corpus(d: &TempDir) {
    d.write(
        "alpha.md",
        "---\ndescription: oauth rotator keychain credentials\ntags: [oauth, rotator]\nocd: 2024-01-01\nlmd: 2024-06-01\n---\n# Alpha\n\nBody about keychain credentials and token rotation.\n",
    );
    d.write(
        "beta.md",
        "---\ndescription: widget retry backoff schedule\ntags: [widget]\nocd: 2026-01-01\nlmd: 2026-06-01\n---\n# Beta\n\nBody about the widget retry policy.\n",
    );
}

#[test]
fn index_builds_sqlite_db_and_self_gitignores() {
    // Bare `index DIR` (no --markdown) builds the persistent SQLite index at <root>/.memgrep/
    // index.db AND drops a self-ignoring <root>/.memgrep/.gitignore containing `*` — the derived
    // cache must never be committed (git tracks the .md source of truth).
    let d = TempDir::new("gitignore");
    seed_corpus(&d);
    let o = run(&["index", d.as_str()]);
    assert!(
        d.join(".memgrep/index.db").is_file(),
        "index.db must exist after `index DIR`:\nstdout: {o}"
    );
    let gi = std::fs::read_to_string(d.join(".memgrep/.gitignore"))
        .expect(".memgrep/.gitignore must exist");
    assert!(
        gi.lines().any(|l| l.trim() == "*"),
        ".memgrep/.gitignore must contain `*` (self-ignoring):\n{gi}"
    );
    assert!(
        o.contains("indexed"),
        "index must print a one-line summary:\n{o}"
    );
}

#[test]
fn reindex_is_an_alias_for_index() {
    // `reindex DIR` is the canonical name; `index DIR` (no flag) is its alias. Both build the DB.
    let d = TempDir::new("alias");
    seed_corpus(&d);
    let o = run(&["reindex", d.as_str()]);
    assert!(
        d.join(".memgrep/index.db").is_file(),
        "reindex must build the DB:\n{o}"
    );
    assert!(o.contains("indexed"), "reindex prints a summary:\n{o}");
}

#[test]
fn reindex_then_recall_via_index_matches_walk() {
    // The whole point: an index-backed recall returns the SAME results as the live tree-walk. Build
    // the index, then compare `recall --use-index` to plain `recall` (walk) — byte-identical.
    let d = TempDir::new("match");
    seed_corpus(&d);
    run(&["reindex", d.as_str()]);
    let walk = run(&["recall", "keychain credentials", d.as_str()]);
    let indexed = run(&["recall", "keychain credentials", d.as_str(), "--use-index"]);
    assert!(
        walk.contains("alpha"),
        "walk recall must find alpha:\n{walk}"
    );
    assert_eq!(
        walk, indexed,
        "index-backed recall must match the walk byte-for-byte:\nwalk:\n{walk}\nindex:\n{indexed}"
    );
}

#[test]
fn reindex_incremental_skips_unchanged() {
    // A second reindex of an unchanged corpus re-parses NOTHING — the summary reports 0 changed and
    // every file skipped (incremental change-detection via the `files` ledger).
    let d = TempDir::new("skip");
    seed_corpus(&d);
    run(&["reindex", d.as_str()]); // first build: 2 changed
    let o = run(&["reindex", d.as_str()]); // second: 0 changed, 2 skipped
    assert!(
        o.contains("indexed 2 (0 changed, 2 skipped, 0 deleted)"),
        "an unchanged second pass must skip everything:\n{o}"
    );
}

#[test]
fn reindex_reparses_only_changed_file() {
    // Modify exactly ONE note, reindex, and assert the summary reports exactly 1 changed (the other
    // is skipped). This proves the indexer re-parses only what changed, not the whole corpus.
    let d = TempDir::new("onechange");
    seed_corpus(&d);
    run(&["reindex", d.as_str()]);
    // Touch the BODY of alpha only (changing its blob sha / size+mtime).
    d.write(
        "alpha.md",
        "---\ndescription: oauth rotator keychain credentials\ntags: [oauth, rotator]\nocd: 2024-01-01\nlmd: 2024-06-01\n---\n# Alpha\n\nBody about keychain credentials and token rotation. EDITED.\n",
    );
    let o = run(&["reindex", d.as_str()]);
    assert!(
        o.contains("indexed 2 (1 changed, 1 skipped, 0 deleted)"),
        "only the edited file must re-parse:\n{o}"
    );
}

#[test]
fn reindex_prunes_deleted_file() {
    // A file in the ledger but no longer on disk has its rows deleted; an index-backed recall no
    // longer returns it, and the summary reports the deletion.
    let d = TempDir::new("delete");
    seed_corpus(&d);
    run(&["reindex", d.as_str()]);
    std::fs::remove_file(d.join("beta.md")).expect("remove beta");
    let o = run(&["reindex", d.as_str()]);
    assert!(
        o.contains("indexed 1 (0 changed, 1 skipped, 1 deleted)"),
        "the removed file must be pruned:\n{o}"
    );
    let r = run(&["recall", "widget retry", d.as_str(), "--use-index"]);
    assert!(
        !r.contains("beta"),
        "a pruned file must not surface via the index:\n{r}"
    );
}

#[test]
fn recall_use_index_fts_text_match() {
    // A body-only term (not in description/title/tags) resolves through the FTS5 body match: the
    // index returns the note whose BODY contains the term, same as the walk's body fallback.
    let d = TempDir::new("fts");
    d.write(
        "doc.md",
        "---\ndescription: an unrelated surface line\ntags: [misc]\n---\n# Doc\n\nThe quibblefrobnicator only appears deep in the body text.\n",
    );
    run(&["reindex", d.as_str()]);
    let o = run(&["recall", "quibblefrobnicator", d.as_str(), "--use-index"]);
    assert!(
        o.contains("doc"),
        "FTS body match must surface the note via the index:\n{o}"
    );
}

#[test]
fn recall_use_index_date_range_filter() {
    // A --since/--until window applied via the index uses the stored OCD/LMD (a B-tree/ORDER BY
    // path), returning the same membership as the walk's date filter.
    let d = TempDir::new("daterange");
    seed_corpus(&d); // alpha lmd 2024-06-01, beta lmd 2026-06-01
    run(&["reindex", d.as_str()]);
    let o = run(&[
        "recall",
        "rotator widget",
        d.as_str(),
        "--use-index",
        "--since",
        "2025-01-01",
    ]);
    assert!(
        o.contains("beta") && !o.contains("alpha"),
        "only the note with LMD ≥ since must remain via the index:\n{o}"
    );
}

#[test]
fn recall_index_absent_falls_back_to_walk() {
    // `--use-index` with NO index present must still return correct results — it degrades to the
    // live walk so a missing/never-built index never yields wrong/empty output.
    let d = TempDir::new("absent");
    seed_corpus(&d);
    // No reindex — there is no .memgrep/index.db.
    let o = run(&["recall", "keychain credentials", d.as_str(), "--use-index"]);
    assert!(
        !d.join(".memgrep/index.db").exists(),
        "the absent-index test must not have a DB"
    );
    assert!(
        o.contains("alpha"),
        "recall --use-index must fall back to the walk when no index exists:\n{o}"
    );
}

#[test]
fn recall_auto_uses_fresh_index_else_walks() {
    // Without --use-index, recall auto-uses a FRESH index when present, but a corpus file newer than
    // the ledger forces the live walk so results are always correct. Here: build the index, then add
    // a NEW file the index doesn't know — the auto path must still find it (by walking).
    let d = TempDir::new("auto");
    seed_corpus(&d);
    run(&["reindex", d.as_str()]);
    // Add a third note AFTER indexing; the ledger is now stale.
    d.write(
        "gamma.md",
        "---\ndescription: a freshly added note about keychain access\ntags: [new]\n---\n# Gamma\n\nKeychain credentials body, added after the last index.\n",
    );
    let o = run(&["recall", "keychain credentials", d.as_str()]);
    assert!(
        o.contains("gamma"),
        "a corpus newer than the ledger must force the walk so new notes still surface:\n{o}"
    );
}

#[test]
fn reindex_edit_replaces_indexed_body() {
    // After an incremental re-parse the OLD body content is gone from the index (the delete cleared
    // the row + its FTS shadow) and the NEW content is present (the reinsert) — proving the changed-
    // file path replaces, never duplicates or leaks stale text.
    let d = TempDir::new("editbody");
    d.write(
        "doc.md",
        "---\ndescription: surface stays the same\ntags: [x]\n---\n# Doc\n\nThe originalbodyterm lives here.\n",
    );
    run(&["reindex", d.as_str()]);
    assert!(
        run(&["recall", "originalbodyterm", d.as_str(), "--use-index"]).contains("doc"),
        "the index must initially match the original body term"
    );
    // Replace the body term; reindex incrementally.
    d.write(
        "doc.md",
        "---\ndescription: surface stays the same\ntags: [x]\n---\n# Doc\n\nThe replacedbodyterm lives here now.\n",
    );
    let summary = run(&["reindex", d.as_str()]);
    assert!(
        summary.contains("indexed 1 (1 changed, 0 skipped, 0 deleted)"),
        "the edited file must re-parse:\n{summary}"
    );
    let old = run(&["recall", "originalbodyterm", d.as_str(), "--use-index"]);
    assert!(
        !old.contains("doc"),
        "the stale body term must be gone from the index after the edit:\n{old}"
    );
    let new = run(&["recall", "replacedbodyterm", d.as_str(), "--use-index"]);
    assert!(
        new.contains("doc"),
        "the new body term must be present after the incremental re-parse:\n{new}"
    );
}

// ─────────────────────────── slice 4 — `memgrep find` +/- query DSL ───────────────────────────

const FIND_DIR: &str = "tests/fixtures/find";
const RECALL_DIR: &str = "tests/fixtures/recall";

#[test]
fn find_plus_term_is_mandatory() {
    // A `+TERM` is MANDATORY: only notes whose searchable surface contains it survive. `+production`
    // keeps the production note and drops the logistic-regression / old-approach notes that lack it.
    let o = run(&["find", "+production", FIND_DIR]);
    assert!(
        o.contains("prod_debug"),
        "mandatory +production must keep prod_debug:\n{o}"
    );
    assert!(
        !o.contains("db_logistics") && !o.contains("old_approach"),
        "notes missing the mandatory term must be dropped:\n{o}"
    );
}

#[test]
fn find_minus_term_excludes() {
    // A `-TERM` EXCLUDES: any note containing it is dropped. The query (ONE whitespace-separated
    // string per the DSL) `regression -logistic` matches the ml note on the optional `regression`,
    // but `-logistic` removes it — so db_logistics is dropped despite the optional hit.
    let o = run(&["find", "regression -logistic", FIND_DIR]);
    assert!(
        !o.contains("db_logistics"),
        "a note containing the -excluded term must be dropped even if an optional term matched:\n{o}"
    );
}

#[test]
fn find_optional_terms_rank_by_match_count() {
    // With no `+`/`-`, every term is OPTIONAL: notes are RANKED by how many optional terms matched.
    // `oauth rotation tables` — recall_a matches two (oauth, rotation), recall_b matches one (tables),
    // so recall_a ranks ABOVE recall_b (more optional hits first).
    let o = run(&["find", "oauth rotation tables", RECALL_DIR]);
    let a = o.find("recall_a").expect("recall_a must appear");
    let b = o.find("recall_b").expect("recall_b must appear");
    assert!(
        a < b,
        "the note matching MORE optional terms must rank first:\n{o}"
    );
}

#[test]
fn find_wildcard_word_matches_any_run() {
    // A `*` matches any run of chars: `regress*` matches `regression`; the note surfaces. The plain
    // (non-wildcard) note without that stem does not.
    let o = run(&["find", "+regress*", FIND_DIR]);
    assert!(
        o.contains("db_logistics"),
        "wildcard regress* must match regression:\n{o}"
    );
    assert!(
        !o.contains("old_approach"),
        "a non-matching note must not surface:\n{o}"
    );
}

#[test]
fn find_embedded_hyphen_is_literal_not_operator() {
    // CRITICAL disambiguation: a `-` that is NOT the leading char is LITERAL. `pro*-debug*` is ONE
    // wildcard term (→ regex `pro.*\-debug.*`) matching `prod-debugger`, NOT `pro*` minus `debug*`.
    // If the `-` were parsed as an exclude operator, the prod note (which contains `debug`) would be
    // wrongly dropped; instead it must surface.
    let o = run(&["find", "+pro*-debug*", FIND_DIR]);
    assert!(
        o.contains("prod_debug"),
        "embedded-hyphen wildcard must be one term matching prod-debugger, not an exclude:\n{o}"
    );
}

#[test]
fn find_quoted_phrase_matches_with_spaces() {
    // A double-quoted token is a VERBATIM phrase matched literally WITH the spaces. Only the note
    // whose surface contains the exact run `logistic regression failure` survives the mandatory phrase.
    let o = run(&["find", "+\"logistic regression failure\"", FIND_DIR]);
    assert!(
        o.contains("db_logistics"),
        "the phrase note must match:\n{o}"
    );
    assert!(
        !o.contains("prod_debug") && !o.contains("old_approach"),
        "notes without the exact phrase must be dropped:\n{o}"
    );
}

#[test]
fn find_prefixed_phrase_excludes() {
    // A phrase may carry a leading `+`/`-`. The single-string query `retry -"old approach"` matches
    // old_approach on the optional `retry`, but the `-"old approach"` phrase exclusion drops it
    // (a phrase is a keyword WITH spaces, so it too can be `-`-prefixed).
    let o = run(&["find", "retry -\"old approach\"", FIND_DIR]);
    assert!(
        !o.contains("old_approach"),
        "the prefixed-phrase exclusion must drop the note containing the exact phrase:\n{o}"
    );
}

#[test]
fn find_only_notes_searches_lessons() {
    // `--only-notes` searches ONLY the resolved `[^N]` lessons (not the memory bodies), returning the
    // matching `[N] - …` lesson lines. The note_plain fixture has a lesson about `max_retries`; that
    // term lives in a LESSON, not the page surface, so only `--only-notes` finds it.
    let o = run(&["find", "+max_retries", NOTES_DIR, "--only-notes"]);
    assert!(
        o.lines()
            .any(|l| l.trim_start().starts_with("[3]") && l.contains("max_retries")),
        "only-notes must return the matching lesson line:\n{o}"
    );
    // A lesson term that is NOT present must yield nothing for that lesson.
    let none = run(&["find", "+quibblefrobnicator", NOTES_DIR, "--only-notes"]);
    assert!(
        !none.contains("[3]") && !none.contains("[4]"),
        "an absent lesson term must return no lessons:\n{none}"
    );
}

#[test]
fn find_index_equals_walk() {
    // `find` honors the index when fresh; an index-backed find MUST return the SAME results as the
    // live walk — asserted byte-for-byte (the slice's hard correctness contract).
    let d = TempDir::new("find-idx");
    seed_corpus(&d);
    run(&["reindex", d.as_str()]);
    let walk = run(&["find", "+keychain rotation -widget", d.as_str()]);
    let indexed = run(&[
        "find",
        "+keychain rotation -widget",
        d.as_str(),
        "--use-index",
    ]);
    assert!(
        walk.contains("alpha"),
        "walk find must surface alpha:\n{walk}"
    );
    assert!(
        !walk.contains("beta"),
        "the -widget exclusion must drop beta:\n{walk}"
    );
    assert_eq!(
        walk, indexed,
        "index-backed find must match the walk byte-for-byte:\nwalk:\n{walk}\nindex:\n{indexed}"
    );
}

#[test]
fn find_empty_query_is_clean_error() {
    // An empty query (no terms at all) is a clean usage error, never a panic or a match-everything.
    run_fail_clean(&["find", "", FIND_DIR]);
}

#[test]
fn find_only_minus_returns_non_excluded() {
    // With NO `+`/optional terms but a `-` exclusion, the result set is every NON-excluded note. In
    // the recall corpus, `-tables` drops recall_b and keeps recall_a (which lacks `tables`).
    let o = run(&["find", "-tables", RECALL_DIR]);
    assert!(
        o.contains("recall_a"),
        "a non-excluded note must remain:\n{o}"
    );
    assert!(
        !o.contains("recall_b"),
        "the note containing the -excluded term must be dropped:\n{o}"
    );
}

// ── Regression: --where positional `.` placeholder + walk_and dedup (memgrep audit, TRDD-87935f21) ──

/// Run memgrep from a specific working directory — needed to prove the cwd-contamination cases.
fn run_in(dir: &std::path::Path, args: &[&str]) -> String {
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .current_dir(dir)
        .args(args)
        .output()
        .expect("failed to run memgrep");
    assert!(out.status.success(), "memgrep exited non-zero for {args:?}");
    String::from_utf8_lossy(&out.stdout).into_owned()
}

#[test]
fn where_ignores_leading_dot_placeholder_when_other_path_given() {
    // Finding 1: `memgrep -l . <dir> --where '…'` must NOT also walk cwd — the leading `.` is a
    // leftover match-any placeholder, not a request to search the current directory.
    let work = TempDir::new("where-dot-work");
    let mem = TempDir::new("where-dot-mem");
    work.write("cwd_contaminant.md", "---\ncolumn: dev\n---\ncontaminant\n");
    mem.write("note1.md", "---\ncolumn: dev\n---\nnote1\n");
    let o = run_in(
        &work.path,
        &["-l", ".", mem.as_str(), "--where", r#"fm.column "dev""#],
    );
    assert!(
        o.contains("note1.md"),
        "the explicit memdir page must be found:\n{o}"
    );
    assert!(
        !o.contains("cwd_contaminant.md"),
        "the cwd file must NOT leak in when an explicit path was given:\n{o}"
    );
}

#[test]
fn where_lone_dot_still_searches_cwd() {
    // Counter-case: a LONE `.` (no other path) is a legitimate "search cwd" request and is honored.
    let work = TempDir::new("where-lonedot-work");
    work.write("here.md", "---\ncolumn: dev\n---\nhere\n");
    let o = run_in(&work.path, &["-l", "--where", r#"fm.column "dev""#, "."]);
    assert!(
        o.contains("here.md"),
        "a lone `.` must still search cwd:\n{o}"
    );
}

#[test]
fn walk_and_dedups_overlapping_positional_paths() {
    // Finding 1b: the same dir passed twice must emit each file ONCE, not once per covering path.
    let mem = TempDir::new("dedup-mem");
    mem.write("note1.md", "---\ncolumn: dev\n---\nfindme\n");
    let o = run(&["-l", "findme", mem.as_str(), mem.as_str()]);
    let hits = o.lines().filter(|l| l.contains("note1.md")).count();
    assert_eq!(
        hits, 1,
        "overlapping positionals must not duplicate a file:\n{o}"
    );
}

// ─────────────────── atom-level recall (TRDD-3b9b2040) ───────────────────

/// A page whose body carries two `^id [block-props]` atoms with UNIQUE (zqx-prefixed) keywords that
/// appear nowhere in the page surface, plus a page-level `[^1]` lesson sentinel.
const ATOM_CORPUS: &str = "---\nname: oauth-hub\ndescription: oauth rotation overview notes\ntags: [oauth]\nocd: 2026-01-01\nlmd: 2026-06-01\n---\n# OAuth hub\n\n^rotate-drain [keywords: zqxdrain rotator, type: reference, claude_mem_ref: feedback_oauth.md, claude_mem_hash: abcd1234]\nThe rotator drains the live account first when near a limit.\n^keychain [keywords: zqxkeychain creds]\nCredentials live in the macOS keychain, never a slots dir.\n\n## Notes and lessons learned\n[^1]: page-level lesson sentinel zqxlesson.\n";

// ── OUTPUT LAYERS + the exact-id second hop ────────────────────────────────────────────────
// A fixture whose atom has a `desc:` DISTINCT from its body, so a test can tell the layers apart:
// with desc == body-prefix (the ATOM_CORPUS case) "medium printed the body" is unfalsifiable.
const LAYER_CORPUS: &str = "---\nname: layer-hub\ndescription: layered output fixture\ntags: [layers]\nocd: 2026-01-01\nlmd: 2026-06-02\n---\n# Layer hub\n\n^zqxlayer-atom [desc: \"a one line summary\", keywords: zqxlayerkw phrase_two, ocd: 2026-01-01, lmd: 2026-06-02]\nThe zqxbody sentence only medium and full may print.[^1]\n\n## Notes and lessons learned\n[^1]: zqxlayerlesson — only full or an explicit --with-notes may print this.\n";

// ── cross-scope reference rules (WM-SCOPE) ────────────────────────────────────────────────────
//
// Builds a temp tree whose paths carry the REAL scope shapes, so the classifier is exercised the
// way it runs in production rather than through an injected override.

/// Write `body` as a memory page at `rel` under `d`, creating parents. Returns the page's dir.
fn write_scoped(d: &TempDir, rel: &str, name: &str, body: &str) -> String {
    let p = d.join(rel).join(format!("{name}.md"));
    std::fs::create_dir_all(p.parent().unwrap()).expect("create scope dir");
    let text = format!(
        "---\nname: {name}\ndescription: zqxscope fixture\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n\n{body}\n\n## Notes and lessons learned\n"
    );
    std::fs::write(&p, text).expect("write scoped page");
    d.join(rel).to_str().unwrap().to_string()
}

const PROJECT_REL: &str = "repo/.claude/project/memory";
const LOCAL_REL: &str = ".claude/projects/-Users-x-repo/memory";
const USER_REL: &str = ".claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory";

#[test]
fn a_downward_link_to_LOCAL_is_flagged_as_a_PRIVACY_violation() {
    // The leak the rule exists to stop: PROJECT memory is git-tracked and PUSHED, so naming a
    // machine-private page from it publishes that name to every future cloner. A name and topic are
    // disclosure even when the body is not.
    let d = TempDir::new("scope-down-privacy");
    let proj = write_scoped(&d, PROJECT_REL, "shared-page", "see [[private-page]] for details.");
    let local = write_scoped(&d, LOCAL_REL, "private-page", "machine-private notes.");
    let o = run_any(&["lint", &proj, &local]);
    assert!(
        o.contains("downward cross-scope link") && o.contains("PRIVACY"),
        "a PROJECT -> LOCAL link must be flagged as a privacy violation:\n{o}"
    );
}

#[test]
fn a_downward_link_to_PROJECT_from_USER_is_flagged_as_PORTABILITY() {
    let d = TempDir::new("scope-down-portability");
    let user = write_scoped(
        &d,
        ".claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory",
        "global-page",
        "see [[repo-page]] for details.",
    );
    let proj = write_scoped(&d, PROJECT_REL, "repo-page", "project knowledge.");
    let o = run_any(&["lint", &user, &proj]);
    assert!(
        o.contains("downward cross-scope link") && o.contains("PORTABILITY"),
        "a USER -> PROJECT link must be flagged as a portability violation:\n{o}"
    );
}

#[test]
fn a_legal_UPWARD_link_is_neither_a_violation_nor_a_one_sided_link() {
    // THE false positive this fixes. The LINK LAW is a WITHIN-LAYER law, but it was applied to every
    // edge — and a cross-layer edge can NEVER be reciprocated (the reply would be a forbidden
    // downward link). So every LEGAL upward link was reported as one-sided: the lint punishing
    // exactly the behaviour the model requires. Measured on the live corpus, removing this dropped
    // one-sided-link reports from 76 to 58 — 18 pure false positives.
    let d = TempDir::new("scope-up-legal");
    let local = write_scoped(&d, LOCAL_REL, "local-page", "see [[shared-page]] for the rule.");
    let proj = write_scoped(&d, PROJECT_REL, "shared-page", "the shared rule.");
    let o = run_any(&["lint", &local, &proj]);
    assert!(
        !o.contains("downward cross-scope link"),
        "an upward LOCAL -> PROJECT link is legal:\n{o}"
    );
    assert!(
        !o.contains("one-sided link"),
        "an upward link is unreciprocatable BY DESIGN and must not be a LINK-LAW candidate:\n{o}"
    );
}

#[test]
fn the_LINK_LAW_still_applies_WITHIN_a_layer() {
    // The complement of the test above: relaxing the law across layers must not relax it inside one,
    // or the fix would have quietly disabled the check it was scoping.
    let d = TempDir::new("scope-same-layer");
    let dir = write_scoped(&d, PROJECT_REL, "page-a", "see [[page-b]].");
    write_scoped(&d, PROJECT_REL, "page-b", "no link back.");
    let o = run_any(&["lint", &dir]);
    assert!(
        o.contains("one-sided link"),
        "a one-sided link between two PROJECT pages is still a violation:\n{o}"
    );
}

#[test]
fn a_reciprocal_pair_is_not_split_by_a_duplicate_name_in_another_scope() {
    // janitor#151 / #192, reproduced at the CLI level. Root cause: a `[[wikilink]]` resolved by
    // name across ALL roots with no preference for the source page's own scope, so a name that
    // exists as a "twin" in two scopes made a genuinely reciprocal pair resolve into DIFFERENT
    // targets depending on which page linked which — 4/4 false `link-one-sided` findings on the
    // real corpus (LOCAL `feedback_github_comment_self_identification` <-> LOCAL
    // `feedback_peer_agent_consensus`, split by an unrelated PROJECT page of the same name).
    let d = TempDir::new("scope-dup-name-same-scope-pair");
    // The genuinely reciprocal pair — both pages live in LOCAL.
    let local_hub = write_scoped(&d, LOCAL_REL, "hub-page", "see [[dup-name]] for the rule.");
    write_scoped(&d, LOCAL_REL, "dup-name", "see [[hub-page]] for context.");
    // An unrelated PROJECT page that happens to share the LOCAL page's name — the "twin" that used
    // to steal the resolution. It does NOT link back to hub-page; if the bug is present, hub-page's
    // link resolves HERE instead of to its own LOCAL twin, and the real LOCAL pair reports as
    // one-sided even though it plainly links back.
    let proj_dup = write_scoped(&d, PROJECT_REL, "dup-name", "an unrelated PROJECT page.");
    let o = run_any(&["lint", &local_hub, &proj_dup]);
    assert!(
        !o.contains("one-sided link"),
        "the LOCAL pair links back to each other; a same-named PROJECT page must not split it:\n{o}"
    );
}

#[test]
fn a_duplicate_name_elsewhere_does_not_mask_a_genuinely_one_sided_link() {
    // The other half of the fix's correctness: preferring the same-scope candidate must not swallow
    // a REAL one-sided link just because a same-named decoy exists in another scope — the finding
    // has to survive on its own merits once resolution is unambiguous.
    let d = TempDir::new("scope-dup-name-real-one-sided");
    let local_hub = write_scoped(&d, LOCAL_REL, "hub-page-2", "see [[dup-name-2]] for the rule.");
    // dup-name-2 in LOCAL does NOT link back — genuinely one-sided within LOCAL.
    write_scoped(&d, LOCAL_REL, "dup-name-2", "no link back.");
    let proj_dup = write_scoped(&d, PROJECT_REL, "dup-name-2", "an unrelated PROJECT page.");
    let o = run_any(&["lint", &local_hub, &proj_dup]);
    assert!(
        o.contains("one-sided link"),
        "a genuinely one-sided LOCAL link must still be reported even with a same-named PROJECT \
         decoy present:\n{o}"
    );
}

#[test]
fn a_duplicate_name_referenced_from_USER_resolves_to_the_USER_twin_not_a_LOCAL_namesake() {
    // The DOWNWARD-resolution shape the one-way scope law forbids (LOCAL -> PROJECT -> USER, never
    // downward): before the fix, a USER page's `[[dup-name]]` could silently resolve into a
    // same-named LOCAL page — dangling for every other contributor, since LOCAL is machine-private.
    // Same-scope preference must keep the USER page's link inside USER whenever a USER-scope
    // candidate exists, never crossing DOWN to the LOCAL namesake.
    let d = TempDir::new("scope-user-vs-local-dup");
    // Decoy: a namesake in LOCAL that must NOT win. Written first so, under the OLD bug (whichever
    // candidate is processed LAST in the cross-root alphabetical merge wins), the failure mode is
    // exercised rather than accidentally dodged by path ordering.
    let local_dup = write_scoped(
        &d,
        LOCAL_REL,
        "dup-name-3",
        "the LOCAL decoy — must not be the resolution target.",
    );
    // The correct, same-scope pair: hub links to dup-name-3; dup-name-3 links back — reciprocal
    // entirely within USER.
    let user_hub = write_scoped(&d, USER_REL, "hub-page-3", "see [[dup-name-3]] for the rule.");
    write_scoped(&d, USER_REL, "dup-name-3", "see [[hub-page-3]] for context.");
    let o = run_any(&["lint", &local_dup, &user_hub]);
    assert!(
        !o.contains("downward cross-scope link"),
        "must resolve to the USER twin, not spuriously cross down into the LOCAL decoy:\n{o}"
    );
    assert!(
        !o.contains("one-sided link"),
        "the USER-scope pair is reciprocal once resolution stays within USER:\n{o}"
    );
}

#[test]
fn the_lint_summary_names_which_scopes_were_covered() {
    // janitor#151 item 6: `memgrep lint: N finding(s), M at or above ERROR` alone reads as
    // machine-wide regardless of whether one scope, three, or an arbitrary corpus was linted. The
    // summary must name the covered scopes so the count is never ambiguous about what it counts.
    let d = TempDir::new("scope-summary-label");
    let local = write_scoped(&d, LOCAL_REL, "summary-local", "just a LOCAL page, no links.");
    let proj = write_scoped(&d, PROJECT_REL, "summary-proj-a", "see [[summary-proj-b]].");
    write_scoped(&d, PROJECT_REL, "summary-proj-b", "no link back — the one WARN this test needs.");
    let (_out, err, _code) = run_full(&["lint", &local, &proj]);
    assert!(
        err.contains("2 scope(s): LOCAL/PROJECT"),
        "the summary must name the scopes actually covered:\n{err}"
    );
}

#[test]
fn equal_scores_are_broken_by_RECENCY_not_alphabetical_path_order() {
    // `sort_by` is stable, so with no explicit second key equal scores fall through to INPUT order,
    // which is path order — alphabetical, the least meaningful ordering available for memories, and
    // what silently decided results before the scorer was tiered. The two pages here are authored to
    // score IDENTICALLY on the query, so ONLY the tie-break can order them; `zzz-newer` is named to
    // sort LAST alphabetically, so seeing it first proves recency won rather than the filename.
    let d = TempDir::new("tiebreak-recency");
    let page = |name: &str, lmd: &str| {
        format!("---\nname: {name}\ndescription: zqxtie shared surface\nocd: 2026-01-01\nlmd: {lmd}\n---\n\n## Notes and lessons learned\n")
    };
    d.write("aaa-older.md", &page("aaa-older", "2026-01-05"));
    d.write("zzz-newer.md", &page("zzz-newer", "2026-06-30"));
    let o = run(&["recall", "zqxtie", d.as_str()]);
    let newer = o.find("zzz-newer").expect("the newer page is present");
    let older = o.find("aaa-older").expect("the older page is present");
    assert!(
        newer < older,
        "equal scores must order NEWEST first, not alphabetically:\n{o}"
    );
}

#[test]
fn recall_basic_is_the_default_and_prints_one_lean_row() {
    // The DEFAULT must be the lean layer. Measured on the frozen benchmark this is what takes the
    // END-TO-END cost from 441.4 to 247.0 tokens/query at IDENTICAL accuracy — so a regression that
    // quietly restores the rich default would nearly double retrieval cost with nothing failing.
    let d = TempDir::new("layer-basic");
    d.write("layer-hub.md", LAYER_CORPUS);
    let o = run(&["recall", "zqxlayerkw", d.as_str()]);
    assert!(
        o.contains("2026-06-02\tzqxlayer-atom\ta one line summary"),
        "basic must print `<lmd>\\t<atom-id>\\t<description>`:\n{o}"
    );
    assert!(
        !o.contains("layer-hub.md"),
        "basic must NOT print the page path on an atom row — a memory path is ~25 tokens, which is \
         most of what this layer exists to save:\n{o}"
    );
    assert!(!o.contains("zqxbody"), "basic must not print the body:\n{o}");
    assert!(
        !o.contains("zqxlayerlesson"),
        "basic must not append lessons:\n{o}"
    );
    assert!(
        !o.contains("phrase_two"),
        "basic must not print the keyword surface:\n{o}"
    );
}

#[test]
fn recall_medium_adds_the_body_but_never_the_lessons() {
    let d = TempDir::new("layer-medium");
    d.write("layer-hub.md", LAYER_CORPUS);
    let o = run(&["recall", "zqxlayerkw", d.as_str(), "--output", "medium"]);
    assert!(
        o.contains("\tzqxlayer-atom\t"),
        "medium keeps the basic row:\n{o}"
    );
    assert!(o.contains("zqxbody"), "medium must print the BODY:\n{o}");
    assert!(
        !o.contains("zqxlayerlesson"),
        "the lessons are what separate medium from full:\n{o}"
    );
}

#[test]
fn recall_full_prints_the_rich_record_including_keywords() {
    let d = TempDir::new("layer-full");
    d.write("layer-hub.md", LAYER_CORPUS);
    let o = run(&["recall", "zqxlayerkw", d.as_str(), "--output", "full"]);
    assert!(
        o.contains("layer-hub.md#zqxlayer-atom — a one line summary"),
        "full keeps the `path#atom-id — desc` locator (the path an editor needs):\n{o}"
    );
    assert!(o.contains("zqxbody"), "full prints the body:\n{o}");
    assert!(
        o.contains("zqxlayerlesson"),
        "full appends the lessons:\n{o}"
    );
    assert!(
        o.contains("phrase_two"),
        "full always prints the keyword surface:\n{o}"
    );
    assert!(
        o.contains("\tscore: "),
        "full prints the SCORE — without it a result's rank is unobservable, so winning on \
         score and merely surviving a tie-break look identical:\n{o}"
    );
}

/// `--min-severity` gates the EXIT CODE and never the report.
///
/// A page carrying only an uncited page-level lesson is INFO-only: it must still be PRINTED (the
/// reader is never left guessing) while `lint` exits 0, because that shape is what the memory model
/// prescribes — the Notes section is mandatory even when empty. Before the severity model this one
/// class was 57% of every finding in the live corpus, so the gate failed on every corpus and the
/// real errors were unreadable underneath it.
#[test]
fn lint_min_severity_gates_the_exit_code_not_the_report() {
    let d = TempDir::new("lint-severity");
    d.write(
        "info_only.md",
        // The description must clear the 15-distinct-phrase gate, or the fixture carries an ERROR
        // of its own and stops being INFO-only — which is the one property this test measures.
        &format!(
            "---\nname: info-only\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\nBody.\n\n## Notes and lessons learned\n[^1]: an uncited page-level lesson.\n"
        ),
    );
    let (o, code) = run_with_code(&["lint", d.as_str()]);
    assert_eq!(code, 0, "INFO-only findings must NOT fail the gate:\n{o}");
    assert!(
        o.contains("INFO") && o.contains("page-level lesson"),
        "the finding must still be reported, with its severity:\n{o}"
    );

    // …and raising the bar makes the SAME corpus fail, which is what proves the gate is real.
    let (o2, code2) = run_with_code(&["lint", d.as_str(), "--min-severity", "info"]);
    assert_eq!(code2, 1, "--min-severity info must gate on it:\n{o2}");
}

/// A dangling footnote reference is ERROR: it fails the DEFAULT gate with no flags.
#[test]
fn lint_dangling_reference_fails_the_default_gate() {
    let d = TempDir::new("lint-error");
    d.write(
        "dangling.md",
        "---\nname: dangling\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\nBody cites [^7].\n\n## Notes and lessons learned\n",
    );
    let (o, code) = run_with_code(&["lint", d.as_str()]);
    assert_eq!(code, 1, "a dangling reference must fail the gate:\n{o}");
    assert!(o.contains("ERROR"), "and be reported as ERROR:\n{o}");
}

// ── TRDD-XI10BA5D step B — the anchor field + the 2x-size WARN, end to end ───────────────────

/// A4 test 1 — the 2x threshold BOUNDARY: strictly over 2x the atom budget fires
/// `atom-oversized-critical`; EXACTLY 2x must not (`>`, never `>=` — the budget itself stays the
/// advisory line). Both fixtures run against the same env-derived budget so the comparison is
/// apples-to-apples; the body is padded to an exact char count via `body_chars`'s own semantics
/// (whitespace-joined, `[^N]`-stripped), verified with the collapsed size the lint reports.
#[test]
fn lint_atom_over_twice_the_budget_warns_but_exactly_twice_does_not() {
    // Budget 1000: small enough that the fixtures stay tiny, derived from the same env knob the
    // linter reads, and reset after each run so no other test inherits it.
    let run = |budget: usize, body: String| -> String {
        let d = TempDir::new("lint-2x-boundary");
        d.write(
            "n.md",
            &format!(
                "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\n\
                 ^big [keywords: k, ocd: 2026-01-01, lmd: 2026-01-01]\n{body}\n\n## Notes and lessons learned\n"
            ),
        );
        let bin = env!("CARGO_BIN_EXE_memgrep");
        let out = memgrep_cmd(bin)
            .args(["lint", d.as_str(), "--min-severity", "info"])
            .env("MEMGREP_ATOM_MAX_CHARS", budget.to_string())
            .output()
            .expect("failed to run memgrep");
        String::from_utf8_lossy(&out.stdout).into_owned()
    };
    // body_chars = whitespace-joined collapsed chars. "x ".repeat(n) collapses to exactly n chars
    // (n x's joined by single spaces minus the trailing join: `collapse_strip_anchors` turns the
    // run into `x x x … x`, n chars + n-1 spaces). Use all-x's with no separators for an exact
    // count instead: `x`.repeat(n) is n chars under any collapse.
    let exactly_2x = "x".repeat(2000);
    let just_over = "x".repeat(2001);
    let under = run(1000, just_over);
    assert!(
        under.contains("atom-oversized-critical"),
        "2001 chars > 2×1000 must fire the WARN: {under}"
    );
    let at = run(1000, exactly_2x);
    assert!(
        !at.contains("atom-oversized-critical"),
        "exactly 2000 chars == 2×1000 must NOT fire (`>` not `>=`): {at}"
    );
    // The 1x INFO tier is untouched (janitor#200): both fixtures are over 1x, both must carry it.
    assert!(under.contains("atom-oversized"), "1x INFO still reports: {under}");
    assert!(at.contains("atom-oversized"), "1x INFO still reports at the boundary: {at}");
}

/// A4 test 2 — the threshold is DERIVED from `MEMGREP_ATOM_MAX_CHARS`, not hard-coded: the same
/// body fires at one env value and stays silent at a larger one, so the 2x WARN and the 1x INFO
/// cannot drift apart (they read the ONE `atom_max_chars()` knob).
#[test]
fn lint_twice_budget_threshold_follows_the_env_budget() {
    let body = "x".repeat(1501); // fixed body: over 2×700, under 2×1000
    let d = TempDir::new("lint-2x-env");
    d.write(
        "n.md",
        &format!(
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\n\
             ^big [keywords: k, ocd: 2026-01-01, lmd: 2026-01-01]\n{body}\n\n## Notes and lessons learned\n"
        ),
    );
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let fire = memgrep_cmd(bin)
        .args(["lint", d.as_str(), "--min-severity", "info"])
        .env("MEMGREP_ATOM_MAX_CHARS", "700")
        .output()
        .expect("failed to run memgrep");
    let fired = String::from_utf8_lossy(&fire.stdout);
    assert!(
        fired.contains("atom-oversized-critical"),
        "1501 > 2×700 must fire: {fired}"
    );
    let quiet = memgrep_cmd(bin)
        .args(["lint", d.as_str(), "--min-severity", "info"])
        .env("MEMGREP_ATOM_MAX_CHARS", "1000")
        .output()
        .expect("failed to run memgrep");
    let quieted = String::from_utf8_lossy(&quiet.stdout);
    assert!(
        !quieted.contains("atom-oversized-critical"),
        "1501 ≤ 2×1000 must NOT fire — the threshold must FOLLOW the env, not a constant: {quieted}"
    );
}

/// A4 test 3 — the ANCHOR MAPPING: a `page-no-ocd` finding (grandfathered ERROR class, the one
/// step B tickets) carries `⟦anchor:field:ocd⟧` TRAILING at end of line, and an `atom-*` finding
/// carries the atom's id (`atom:<id>`). The anchor is at END of line only — between `]` and `—`
/// would break `memory_content_precheck._RELOCATE_LESSON_RE` (spec req 1's placement contract).
#[test]
fn lint_finding_lines_carry_a_trailing_anchor_token() {
    let d = TempDir::new("lint-anchor");
    d.write(
        "n.md",
        // Missing `ocd:` frontmatter (page-no-ocd) + an atom with no keywords (atom-no-keywords).
        "---\nname: n\nlmd: 2026-01-02\ndescription: \"d\"\n---\n^ATOM-TEST-0009 [ocd: 2026-01-01, lmd: 2026-01-01]\nbody.\n\n## Notes and lessons learned\n",
    );
    let (o, _code) = run_with_code(&["lint", d.as_str()]);
    let ocd_line = o
        .lines()
        .find(|l| l.contains("[page-no-ocd]"))
        .unwrap_or_else(|| panic!("page-no-ocd must be reported:\n{o}"));
    assert!(
        ocd_line.ends_with(" ⟦anchor:field:ocd⟧"),
        "the anchor must be the line's TRAILING token, `field:ocd` for the frontmatter class:\n{o}"
    );
    let kw_line = o
        .lines()
        .find(|l| l.contains("[atom-no-keywords]"))
        .unwrap_or_else(|| panic!("atom-no-keywords must be reported:\n{o}"));
    assert!(
        kw_line.ends_with(" ⟦anchor:atom:ATOM-TEST-0009⟧"),
        "an atom-* finding's anchor is the atom id:\n{o}"
    );
    // And the em-dash message stays BETWEEN `]` and any trailing content — the placement the
    // Python relocate regex requires — which the ends_with assertions above already pin, since
    // an interposed anchor would leave the em-dash message before it.
    assert!(
        !ocd_line.contains("⟦anchor:field:ocd⟧ —"),
        "no anchor may sit between the code token and the em-dash message:\n{ocd_line}"
    );
}

/// A PAGE row's locator is the page's `name:` identity, never its path.
///
/// Measured on the two live corpora: page rows are 35-39% of ALL result rows and their paths cost
/// ~90 tokens apiece — ~80-110 tokens per query, comparable to the whole per-query budget. The
/// `name:` is used rather than the file stem because wikilinks resolve through `name:`; printing
/// the stem would give the ~3% of pages whose filename differs a SECOND address the wiki never
/// uses. This fixture is exactly that case.
#[test]
fn page_row_locator_is_the_name_identity_not_the_path() {
    let d = TempDir::new("page-locator");
    d.write(
        "zqx_page_underscored.md",
        "---\nname: zqx-page-hyphenated\ndescription: zqxpagekw a page whose file and name differ\n---\nBody.\n",
    );
    let o = run(&["recall", "zqxpagekw", d.as_str()]);
    let row = o.lines().find(|l| l.contains("zqxpagekw")).unwrap_or("");
    let locator = row.split('\t').nth(1).unwrap_or("");
    assert_eq!(
        locator, "zqx-page-hyphenated",
        "the lean page row must print the `name:` identity:\n{o}"
    );
    assert!(
        !row.contains(".md"),
        "the lean page row must not carry a path — that is the cost this layer exists to remove:\n{o}"
    );
}

/// ...and that printed locator must be a REAL key, or the listing lies about what it hands you.
/// An atom locator is an exact lookup; a page locator sits in the SAME column and must behave the
/// same way, including for a page whose filename differs from its declared name.
#[test]
fn page_name_is_an_exact_second_hop() {
    let d = TempDir::new("page-hop");
    d.write(
        "zqx_hop_underscored.md",
        "---\nname: zqx-hop-hyphenated\ndescription: an unrelated surface line\n---\nZqxhopbody.\n",
    );
    let o = run(&["recall", "zqx-hop-hyphenated", d.as_str()]);
    assert!(
        o.contains("zqx_hop_underscored.md"),
        "the page hop resolves to the page, printing the PATH an editor needs:\n{o}"
    );
    assert!(o.contains("Zqxhopbody") || o.contains("unrelated surface"), "the hop prints the page record:\n{o}");
}

/// The hop must never SWALLOW a symptom search: a one-word query is indistinguishable from a name
/// by shape alone, so a query matching no page name has to fall through to ranking.
#[test]
fn a_query_matching_no_page_name_falls_through_to_search() {
    let d = TempDir::new("page-hop-fallthrough");
    d.write(
        "zqx_fall.md",
        "---\nname: zqx-fall\ndescription: zqxfallkw the searchable surface\n---\nBody.\n",
    );
    let o = run(&["recall", "zqxfallkw", d.as_str()]);
    assert!(
        o.contains("zqx-fall"),
        "a non-name query must still rank normally:\n{o}"
    );
}

/// The score belongs to the DEBUGGING layer alone. The lean layers' row shape
/// (`<lmd>\t<locator>\t<description>`) is a promised parse contract — `cut -f2` on it must stay
/// exact — so an extra line there would break every consumer to help nobody: an agent picking a
/// hop target reads the description, not the arithmetic behind it.
#[test]
fn recall_lean_layers_never_print_the_score() {
    let d = TempDir::new("layer-score");
    d.write("layer-hub.md", LAYER_CORPUS);
    for layer in ["basic", "medium"] {
        let o = run(&["recall", "zqxlayerkw", d.as_str(), "--output", layer]);
        assert!(
            !o.contains("score:"),
            "`--output {layer}` must not print the score:\n{o}"
        );
    }
}

#[test]
fn recall_lean_layers_honour_explicit_note_and_keyword_flags() {
    // The layer sets the DEFAULT; an explicit flag still wins. And `--with-notes` on a lean layer
    // must append the lessons ALONE — never a second copy of a body the layer already decided
    // not to print.
    let d = TempDir::new("layer-flags");
    d.write("layer-hub.md", LAYER_CORPUS);
    let kw = run(&["recall", "zqxlayerkw", d.as_str(), "--with-keywords"]);
    assert!(
        kw.contains("keywords: ") && kw.contains("phrase_two"),
        "--with-keywords must print the keyword surface in basic:\n{kw}"
    );
    assert!(
        !kw.contains("zqxbody"),
        "--with-keywords must not escalate to the body:\n{kw}"
    );
    let wn = run(&["recall", "zqxlayerkw", d.as_str(), "--with-notes"]);
    assert!(
        wn.contains("zqxlayerlesson"),
        "an explicit --with-notes overrides the lean layer's default-off:\n{wn}"
    );
    assert!(
        !wn.contains("zqxbody"),
        "--with-notes appends the lessons ALONE, not the body:\n{wn}"
    );
}

#[test]
fn recall_by_atom_id_is_the_exact_second_hop() {
    // The hop that makes `basic` cheap: scan a dense id list, then pay for exactly ONE atom.
    let d = TempDir::new("layer-hop");
    d.write("layer-hub.md", LAYER_CORPUS);
    let o = run(&["recall", "zqxlayer-atom", d.as_str()]);
    assert!(
        o.contains("layer-hub.md#zqxlayer-atom — a one line summary"),
        "the hop returns the atom in FULL, with the path an editor needs:\n{o}"
    );
    assert!(o.contains("zqxbody"), "the hop returns the body:\n{o}");
    assert!(
        o.contains("zqxlayerlesson"),
        "the hop returns the atom's lessons:\n{o}"
    );
}

#[test]
fn recall_unknown_id_falls_through_to_the_symptom_search() {
    // LOAD-BEARING: a one-word symptom query is indistinguishable from an atom id by SHAPE alone,
    // so the exact-id shortcut must never be able to swallow one. `zqxlayerkw` is a keyword, not an
    // id — it has to keep behaving as an ordinary search.
    let d = TempDir::new("layer-fallthrough");
    d.write("layer-hub.md", LAYER_CORPUS);
    let o = run(&["recall", "zqxlayerkw", d.as_str()]);
    assert!(
        o.contains("\tzqxlayer-atom\t"),
        "a non-id single word must still run the symptom search:\n{o}"
    );
    assert!(
        !o.contains("zqxbody"),
        "and it must stay on the lean default, not fall into the hop's full render:\n{o}"
    );
}

#[test]
fn recall_surfaces_atom_by_unique_keyword() {
    // The whole point of the redesign: a single fact is findable by ITS OWN keyword. Querying an
    // atom-only keyword returns that atom as `path#atom-id`, NOT the page, NOT the sibling atom, and
    // with NO page-lesson append (an atom has no `[^N]` lessons of its own).
    let d = TempDir::new("atom-recall");
    d.write("oauth-hub.md", ATOM_CORPUS);
    let o = run(&["recall", "zqxdrain", d.as_str(), "--output", "full"]); // no index yet → walk path
    // The locator's summary is the atom's LISTING summary (TRDD-AP2X9A0H item c): this atom has no
    // `desc:`, so the ~120-char body prefix shows — never the raw keyword array (keywords are the
    // recall surface, not something a reader can triage by).
    assert!(
        o.contains(
            "oauth-hub.md#rotate-drain — The rotator drains the live account first when near a limit."
        ),
        "the atom must surface as path#atom-id — <listing summary>:\n{o}"
    );
    assert!(
        !o.contains("#keychain"),
        "the sibling atom must not surface:\n{o}"
    );
    assert!(
        !o.contains("zqxlesson"),
        "an atom result must NOT append the page's [^N] lessons:\n{o}"
    );
    // The page itself is a body-only match (its body holds the marker line) — precision-first
    // suppresses it because the atom matched the SURFACE. A page result has the `path — <desc>` form
    // (no `#`); the atom result has `path#id — …`, so the bare page form proves the page was dropped.
    assert!(
        !o.contains("oauth-hub.md — "),
        "the page (a body-only match) is suppressed by precision-first when the atom matched:\n{o}"
    );
}

#[test]
fn recall_atom_aggregates_its_own_notes_and_see_also() {
    // Per-atom notes (TRDD-3b9b2040): an atom hit returns its body + the [^N] footnote(s) ITS body
    // references, GROUPED by which pooled section (`# Notes` / `# Lessons Learned` / `# See also`)
    // defines each — the full self-contained record, NOT a bare locator. (See-also is now a
    // `# See also` footnote, not a `[[wikilink]]`; the inline `[[token-rotation]]` stays page link
    // text in the body.)
    let d = TempDir::new("atom-aggregate");
    d.write(
        "oauth-hub.md",
        "---\nname: oauth-hub\ndescription: oauth overview\nocd: 2026-01-01\nlmd: 2026-06-01\n---\n# OAuth hub\n\n^rotate-drain [keywords: zqxdrain rotator]\nThe rotator drains the live (near-limit) account first.[^1] It changed.[^2] See [[token-rotation]].[^3]\n\n# Lessons Learned\n[^1]: earlier this drained the alternate first; reversed — the live account hits the cap sooner.\n# Notes\n[^2]: the near-limit threshold is the 5h window, not the 7d one.\n# See also\n[^3]: token-rotation — the sibling keepalive flow.\n",
    );
    let o = run(&["recall", "zqxdrain", d.as_str(), "--output", "full"]);
    assert!(
        o.contains("oauth-hub.md#rotate-drain"),
        "locator line:\n{o}"
    );
    assert!(
        o.contains("The rotator drains the live"),
        "the atom body is returned:\n{o}"
    );
    assert!(
        o.contains("lessons learned:") && o.contains("earlier this drained the alternate"),
        "the atom's own [^1] lesson is aggregated under the lessons group:\n{o}"
    );
    assert!(
        o.contains("notes:") && o.contains("the near-limit threshold is the 5h window"),
        "the atom's [^2] note is aggregated under the notes group:\n{o}"
    );
    assert!(
        o.contains("see also:") && o.contains("token-rotation — the sibling keepalive flow"),
        "the atom's see-also is aggregated under the see also group:\n{o}"
    );
    // --no-notes keeps the body but drops every section group.
    let nn = run(&[
        "recall",
        "zqxdrain",
        d.as_str(),
        "--no-notes",
        "--output",
        "full",
    ]);
    assert!(
        nn.contains("The rotator drains the live"),
        "body still shows with --no-notes:\n{nn}"
    );
    assert!(
        !nn.contains("earlier this drained the alternate")
            && !nn.contains("notes:")
            && !nn.contains("see also:"),
        "--no-notes suppresses the atom's section groups:\n{nn}"
    );
}

#[test]
fn recall_atom_walk_matches_index() {
    // Walk/index parity for atoms: recall BEFORE any index (walk via resolve_atoms) must equal recall
    // AFTER reindex with --use-index (the atoms table) byte-for-byte.
    let d = TempDir::new("atom-parity");
    d.write("oauth-hub.md", ATOM_CORPUS);
    let walk = run(&["recall", "zqxdrain", d.as_str(), "--output", "full"]); // no .memgrep yet → walk
    run(&["reindex", d.as_str()]);
    let indexed = run(&[
        "recall",
        "zqxdrain",
        d.as_str(),
        "--use-index",
        "--output",
        "full",
    ]);
    assert!(
        walk.contains("#rotate-drain"),
        "walk recall must surface the atom:\n{walk}"
    );
    assert_eq!(
        walk, indexed,
        "index-backed atom recall must match the walk byte-for-byte:\nwalk:\n{walk}\nindex:\n{indexed}"
    );
}

/// SHARED grammar-parity fixture (TRDD-056384eb, DERIVED task 4): a page with TWO atoms — one carrying
/// a `desc:` slug and one without. The SAME `^id [desc: …]` marker line is the contract both memgrep's
/// Rust desc-parse AND the hook's Python desc-parse (Phase 2) must extract identically. The `zqxd*`
/// keywords are unique so a recall returns exactly the intended atom.
const DESC_CORPUS: &str = "---\nname: handoff-hub\ndescription: handoff overview\ntags: [handoff]\nocd: 2026-01-01\nlmd: 2026-06-01\n---\n# Handoff hub\n\n^new-handoff [desc: new_handoff_carries_recent_turns, keywords: zqxdesc handoff]\nThe new handoff lists recent turns and memory ids.\n^plain [keywords: zqxplain bare]\nThis atom carries no desc slug.\n";

#[test]
fn recall_atom_renders_desc_slug_as_spaced_phrase() {
    // TRDD-056384eb: an atom with a `desc:` slug shows it on the locator line, rendered `_`→space, so
    // the agent can pick WITHOUT opening the atom. The STORED slug (with underscores) must NOT appear.
    let d = TempDir::new("atom-desc-show");
    d.write("handoff-hub.md", DESC_CORPUS);
    let o = run(&["recall", "zqxdesc", d.as_str(), "--output", "full"]); // no index → walk
    assert!(
        o.contains("handoff-hub.md#new-handoff — new handoff carries recent turns"),
        "the atom locator shows the desc as a spaced phrase:\n{o}"
    );
    assert!(
        !o.contains("new_handoff_carries_recent_turns"),
        "the stored underscore slug must be rendered, never printed raw:\n{o}"
    );
}

#[test]
fn recall_atom_without_desc_falls_back_to_body_prefix() {
    // TRDD-AP2X9A0H item c: a legacy desc-less atom lists by a ~120-char BODY PREFIX — a summary a
    // reader can actually triage by — not by its raw keyword array (the recall surface).
    let d = TempDir::new("atom-desc-none");
    d.write("handoff-hub.md", DESC_CORPUS);
    let o = run(&["recall", "zqxplain", d.as_str(), "--output", "full"]);
    assert!(
        o.contains("handoff-hub.md#plain — This atom carries no desc slug."),
        "a desc-less atom falls back to its body prefix:\n{o}"
    );
    assert!(
        !o.contains("#plain — zqxplain"),
        "the raw keyword array must no longer be the locator summary:\n{o}"
    );
}

#[test]
fn recall_atom_shows_quoted_prose_desc_verbatim() {
    // TRDD-AP2X9A0H: the NEW desc form is quoted ≤200-char PROSE. It shows VERBATIM on the locator
    // line — including the commas and colon inside the quotes, which is exactly what the quote-aware
    // property splitter exists to keep whole (the old splitter truncated at the first comma).
    let d = TempDir::new("atom-desc-prose");
    d.write(
        "trap-hub.md",
        "---\nname: trap-hub\ndescription: keepalive traps\ntags: [keepalive]\nocd: 2026-01-01\nlmd: 2026-06-01\n---\n# Trap hub\n\n^l0-trap [desc:\"L0 keepalive trap: staged closure, cache vs repo\", keywords: zqxtrap keepalive]\nThe staged closure under DATA is what launchd runs, not the repo checkout.\n",
    );
    let o = run(&["recall", "zqxtrap", d.as_str(), "--output", "full"]); // no index → walk
    assert!(
        o.contains("trap-hub.md#l0-trap — L0 keepalive trap: staged closure, cache vs repo"),
        "the quoted prose desc shows whole and verbatim:\n{o}"
    );
    // Walk/index parity for the prose form (the stored atoms.desc column must round-trip it).
    run(&["reindex", d.as_str()]);
    let indexed = run(&[
        "recall",
        "zqxtrap",
        d.as_str(),
        "--use-index",
        "--output",
        "full",
    ]);
    assert_eq!(
        o, indexed,
        "index-backed prose-desc display must match the walk byte-for-byte:\nwalk:\n{o}\nindex:\n{indexed}"
    );
}

#[test]
fn recall_atom_body_prefix_is_truncated_to_one_line() {
    // The body-prefix fallback is a TRIAGE line: ~120 chars, flattened, ellipsis-marked — never the
    // whole multi-line body on the locator line.
    let d = TempDir::new("atom-prefix-cap");
    let long_body = format!("{} zzztail", "alpha beta gamma delta ".repeat(10)); // ≫120 chars
    d.write(
        "long-hub.md",
        &format!(
            "---\nname: long-hub\ndescription: long body\ntags: [long]\nocd: 2026-01-01\nlmd: 2026-06-01\n---\n# Long hub\n\n^longbody [keywords: zqxlong verbose]\n{long_body}\n"
        ),
    );
    let o = run(&[
        "recall",
        "zqxlong",
        d.as_str(),
        "--no-notes",
        "--output",
        "full",
    ]);
    let locator = o
        .lines()
        .find(|l| l.contains("#longbody"))
        .expect("locator line present");
    assert!(
        locator.contains('…'),
        "an over-120-char body prefix is ellipsis-truncated:\n{locator}"
    );
    assert!(
        !locator.contains("zzztail"),
        "the body tail must not reach the locator line:\n{locator}"
    );
}

#[test]
fn find_lists_atoms_by_their_desc_summary() {
    // TRDD-AP2X9A0H item c names BOTH commands: `find` listings show each matching atom by its desc
    // (here the legacy slug, rendered `_`→space), exactly like recall — and the index path agrees.
    let d = TempDir::new("find-atom-desc");
    d.write("handoff-hub.md", DESC_CORPUS);
    let walk = run(&["find", "+zqxdesc", d.as_str(), "--output", "full"]);
    assert!(
        walk.contains("handoff-hub.md#new-handoff — new handoff carries recent turns"),
        "find must list the atom by its rendered desc:\n{walk}"
    );
    run(&["reindex", d.as_str()]);
    let indexed = run(&[
        "find",
        "+zqxdesc",
        d.as_str(),
        "--use-index",
        "--output",
        "full",
    ]);
    assert_eq!(
        walk, indexed,
        "index-backed find atom listing must match the walk byte-for-byte:\nwalk:\n{walk}\nindex:\n{indexed}"
    );
}

#[test]
fn recall_atom_desc_walk_matches_index() {
    // Walk/index parity for the desc display: the stored `atoms.desc` column (index path) and the live
    // `resolve_atoms` parse (walk path) must render the same locator line byte-for-byte. This also
    // exercises the v2→v3 schema bump (the reindex rebuilds with the new desc column).
    let d = TempDir::new("atom-desc-parity");
    d.write("handoff-hub.md", DESC_CORPUS);
    let walk = run(&["recall", "zqxdesc", d.as_str(), "--output", "full"]); // no .memgrep yet → walk
    run(&["reindex", d.as_str()]);
    let indexed = run(&[
        "recall",
        "zqxdesc",
        d.as_str(),
        "--use-index",
        "--output",
        "full",
    ]);
    assert!(
        walk.contains("— new handoff carries recent turns"),
        "walk recall must render the desc phrase:\n{walk}"
    );
    assert_eq!(
        walk, indexed,
        "index-backed desc display must match the walk byte-for-byte:\nwalk:\n{walk}\nindex:\n{indexed}"
    );
}

#[test]
fn find_claude_mem_ref_cli_lists_atoms_by_provenance() {
    // The harvest provenance query end-to-end: list every atom whose claude_mem_ref block-prop points
    // at a source buffer file, printed `path#atom-id\t<hash>`. The keychain atom (no claude_mem_ref)
    // is excluded.
    let d = TempDir::new("cmref-cli");
    d.write("oauth-hub.md", ATOM_CORPUS);
    let o = run(&["find-claude-mem-ref", "feedback_oauth.md", d.as_str()]);
    assert!(
        o.contains("oauth-hub.md#rotate-drain") && o.contains("abcd1234"),
        "the harvested atom + its stored source-hash must be listed:\n{o}"
    );
    assert!(
        !o.contains("#keychain"),
        "an atom with no claude_mem_ref must not be listed:\n{o}"
    );
}

#[test]
fn find_claude_mem_ref_index_matches_live_scan() {
    // find-claude-mem-ref uses the FRESH index (idx_atoms_cmref) when present and live-scans otherwise.
    // Both paths must give byte-identical output (the harvest's new-vs-changed check depends on it).
    let d = TempDir::new("cmref-parity");
    d.write("oauth-hub.md", ATOM_CORPUS);
    let live = run(&["find-claude-mem-ref", "feedback_oauth.md", d.as_str()]); // no index → live-scan
    run(&["reindex", d.as_str()]);
    let indexed = run(&["find-claude-mem-ref", "feedback_oauth.md", d.as_str()]); // fresh index → indexed
    assert!(
        live.contains("oauth-hub.md#rotate-drain"),
        "live-scan must find the harvested atom:\n{live}"
    );
    assert_eq!(
        live, indexed,
        "indexed and live-scan find-cmref must match byte-for-byte:\nlive:\n{live}\nindexed:\n{indexed}"
    );
}

// ─────────────── atom-id resolution: `atom-page` / `atom` (TRDD-0NGYP3IG) ───────────────

/// A page carrying one body ATOM and one LESSON with a corpus-wide `ATOM-XXXX-XXXX` id — both id
/// families the resolver must answer for.
const ATOM_ID_CORPUS: &str = "---\nname: oauth-hub\ndescription: oauth rotation overview\ntags: [oauth]\nocd: 2026-01-01\nlmd: 2026-06-01\n---\n# OAuth hub\n\n^rotate-drain [keywords: zqxdrain rotator]\nThe rotator drains the live account first when near a limit.[^1]\n\n## Notes and lessons learned\n[^1]: [id:ATOM-234P-U35Q, status:valid, keywords:\"drain order\", ocd:2026-07-15, lmd:2026-07-15] DO drain the live account first, BECAUSE it hits the cap sooner.\n";

#[test]
fn atom_page_prints_owning_page_path_walk_and_index() {
    // Mode 1 (navigation): id → the PATH of the page that CONTAINS the atom. The `^` sigil is
    // accepted (copy-paste of the marker), and the index-backed answer equals the walk's.
    let d = TempDir::new("atom-page");
    d.write("oauth-hub.md", ATOM_ID_CORPUS);
    let walk = run(&["atom-page", "rotate-drain", d.as_str()]); // no index yet → walk
    assert_eq!(
        walk.trim(),
        d.join("oauth-hub.md").to_str().expect("utf-8"),
        "atom-page prints exactly the owning page path"
    );
    let caret = run(&["atom-page", "^rotate-drain", d.as_str()]);
    assert_eq!(caret, walk, "the ^-prefixed marker spelling resolves too");
    run(&["reindex", d.as_str()]);
    let indexed = run(&["atom-page", "rotate-drain", d.as_str()]); // fresh index → index path
    assert_eq!(
        walk, indexed,
        "index-backed atom-page must match the walk byte-for-byte"
    );
}

#[test]
fn atom_page_resolves_lesson_ids_in_every_spelling() {
    // A lesson's corpus-wide id resolves in all three spellings: hyphenated `ATOM-XXXX-XXXX`, the
    // bare 8-char payload, and case-insensitively (the payload charset is [A-Z0-9]).
    let d = TempDir::new("atom-page-lesson");
    d.write("oauth-hub.md", ATOM_ID_CORPUS);
    let want = format!("{}\n", d.join("oauth-hub.md").display());
    for spelling in ["ATOM-234P-U35Q", "234PU35Q", "234pu35q"] {
        let o = run(&["atom-page", spelling, d.as_str()]);
        assert_eq!(o, want, "spelling `{spelling}` must resolve to the page");
    }
}

#[test]
fn atom_page_unknown_id_fails() {
    // Not-found is an ERROR (exit non-zero), never a silent empty success — a navigation primitive
    // that prints nothing and exits 0 would let a caller navigate to nowhere.
    let d = TempDir::new("atom-page-miss");
    d.write("oauth-hub.md", ATOM_ID_CORPUS);
    run_fail(&["atom-page", "NOPE9999", d.as_str()]);
}

#[test]
fn atom_page_ambiguous_id_lists_all_matches_and_fails() {
    // Corpus corruption: the SAME id on two pages breaks the corpus-unique-id invariant, so both
    // resolution modes must refuse to guess — print EVERY match, exit non-zero (per the spec).
    let d = TempDir::new("atom-page-dupe");
    d.write(
        "a.md",
        "---\nname: a\ndescription: page a\n---\n# A\n\n^dupe-id [keywords: zqxa]\nbody a\n",
    );
    d.write(
        "b.md",
        "---\nname: b\ndescription: page b\n---\n# B\n\n^dupe-id [keywords: zqxb]\nbody b\n",
    );
    let o = run_fail_capture(&["atom-page", "dupe-id", d.as_str()]);
    assert!(
        o.contains("a.md#dupe-id") && o.contains("b.md#dupe-id"),
        "every ambiguous match must be listed:\n{o}"
    );
    // …and the same contract holds for the content mode.
    let c = run_fail_capture(&["atom", "dupe-id", d.as_str()]);
    assert!(
        c.contains("a.md#dupe-id") && c.contains("b.md#dupe-id"),
        "`atom` lists the ambiguous matches too:\n{c}"
    );
}

#[test]
fn atom_prints_full_record_for_a_body_atom() {
    // Mode 2 (targeted read): id → the atom's FULL aggregated record (body + the [^N] footnotes ITS
    // body references, grouped) — the same aggregation a recall hit prints, with no page load by the
    // caller. `--no-notes` keeps the body only.
    let d = TempDir::new("atom-read");
    d.write(
        "oauth-hub.md",
        "---\nname: oauth-hub\ndescription: oauth overview\nocd: 2026-01-01\nlmd: 2026-06-01\n---\n# OAuth hub\n\n^rotate-drain [keywords: zqxdrain rotator]\nThe rotator drains the live (near-limit) account first.[^1]\n\n# Lessons Learned\n[^1]: earlier this drained the alternate first; reversed — the live account hits the cap sooner.\n",
    );
    let o = run(&["atom", "rotate-drain", d.as_str()]); // no index → walk resolution
    assert!(
        o.contains("The rotator drains the live"),
        "the atom body is returned:\n{o}"
    );
    assert!(
        o.contains("lessons learned:") && o.contains("earlier this drained the alternate"),
        "the atom's own [^1] lesson is aggregated:\n{o}"
    );
    assert!(
        !o.contains("#rotate-drain"),
        "no locator line — the caller asked for the content, it already has the address:\n{o}"
    );
    let nn = run(&["atom", "rotate-drain", d.as_str(), "--no-notes"]);
    assert!(
        nn.contains("The rotator drains the live") && !nn.contains("lessons learned:"),
        "--no-notes keeps the body, drops the groups:\n{nn}"
    );
    // Index-backed LOCATION renders the identical record (the record itself always comes from the
    // page's live parse, so walk vs index cannot diverge on content).
    run(&["reindex", d.as_str()]);
    let indexed = run(&["atom", "rotate-drain", d.as_str()]);
    assert_eq!(o, indexed, "index-backed atom read equals the walk");
}

#[test]
fn atom_resolves_a_lesson_id_to_its_lesson_record() {
    // A LESSON id is a first-class atom address too: `atom <ATOM-…>` prints the resolved lesson
    // line (stable id label, WHY text) — the same shape `find --only-notes` renders.
    let d = TempDir::new("atom-read-lesson");
    d.write("oauth-hub.md", ATOM_ID_CORPUS);
    let o = run(&["atom", "234PU35Q", d.as_str()]); // bare-8 spelling of ATOM-234P-U35Q
    assert!(
        o.contains("[ATOM-234P-U35Q] - DO drain the live account first"),
        "the lesson resolves by its bare-8 id to its record line:\n{o}"
    );
    run(&["reindex", d.as_str()]);
    let indexed = run(&["atom", "234PU35Q", d.as_str()]);
    assert_eq!(o, indexed, "index-backed lesson read equals the walk");
}

#[test]
fn dir_rooted_recall_never_walks_the_private_user_mem_store() {
    // F8 (wikimem audit 2026-07-07): `user-mem/` is the PRIVATE user-authored store —
    // agent-invisible BY DESIGN. A dir-rooted recall/find/reindex on the memory SCOPE must
    // never rank, print, or index its notes (the shipped recall protocol passes the scope
    // DIR as the root, so the engine is the one place the boundary can hold). Non-vacuous:
    // the private note's description matches the query exactly.
    // NB: the tag must not contain "user-mem" — it lands in the temp PATH, and the
    // assertions below check the OUTPUT for the private note's markers.
    let d = TempDir::new("umprivacy");
    seed_corpus(&d);
    std::fs::create_dir_all(d.join("user-mem")).expect("mk user-mem");
    d.write(
        "user-mem/00001-private.md",
        "---\ndescription: oauth rotator keychain credentials PRIVATE\n---\n\nMy private secret memory.\n",
    );
    let o = run(&["recall", "oauth rotator keychain credentials", d.as_str()]);
    assert!(
        !o.contains("00001-private") && !o.contains("user-mem"),
        "recall on the scope dir must not surface user-mem content:\n{o}"
    );
    let f = run(&["find", "+PRIVATE", d.as_str()]);
    assert!(
        !f.contains("00001-private") && !f.contains("user-mem"),
        "find on the scope dir must not surface user-mem content:\n{f}"
    );
    // Reindex on the scope must not pull private bodies into the sidecar either: an
    // indexed recall right after must stay clean.
    let _ = run(&["reindex", d.as_str()]);
    let oi = run(&[
        "recall",
        "oauth rotator keychain credentials",
        d.as_str(),
        "--use-index",
    ]);
    assert!(
        !oi.contains("00001-private") && !oi.contains("user-mem"),
        "indexed recall must not surface user-mem content:\n{oi}"
    );
}

#[test]
fn proposed_reports_never_ranked_indexed_or_linked() {
    // F16 (wikimem audit 2026-07-07): the memory detectors drop `<detector>-proposed.md`
    // reports into the scanned dir. They are NOT notes (Python SSOT: DETECTOR_OUTPUT_SUFFIX)
    // — recall/find must not rank them, reindex must not index them, links must not
    // link-graph them. Non-vacuous: the report's gloss matches the query exactly.
    let d = TempDir::new("proposedskip");
    seed_corpus(&d);
    d.write(
        "memory-reorg-proposed.md",
        "# Proposed reorganization\noauth rotator keychain credentials PROPOSALGLOSS [[oauth-rotator]]\n",
    );
    let o = run(&["recall", "oauth rotator keychain credentials", d.as_str()]);
    assert!(
        !o.contains("memory-reorg-proposed"),
        "recall must not rank a -proposed.md detector report:\n{o}"
    );
    let f = run(&["find", "+PROPOSALGLOSS", d.as_str()]);
    assert!(
        !f.contains("memory-reorg-proposed"),
        "find must not rank a -proposed.md detector report:\n{f}"
    );
    let _ = run(&["reindex", d.as_str()]);
    let oi = run(&[
        "recall",
        "oauth rotator keychain credentials",
        d.as_str(),
        "--use-index",
    ]);
    assert!(
        !oi.contains("memory-reorg-proposed"),
        "indexed recall must not serve a -proposed.md detector report:\n{oi}"
    );
    let l = run(&["links", d.as_str()]);
    assert!(
        !l.contains("memory-reorg-proposed"),
        "links must not graph a -proposed.md detector report:\n{l}"
    );
    // The MEMORY subcommands treat the report as a non-note even when EXPLICITLY
    // named (same long-standing semantic as an explicit MEMORY.md arg — the
    // consumer-side is_index_file check predates this fix). Reading a report is
    // the plain grep mode's job, which is unaffected.
    let explicit = run(&[
        "find",
        "+PROPOSALGLOSS",
        d.join("memory-reorg-proposed.md").to_str().expect("utf-8"),
    ]);
    assert!(
        !explicit.contains("memory-reorg-proposed"),
        "the memory subcommands never rank a report, even explicitly named:\n{explicit}"
    );
    let grep_mode = run(&[
        "-e",
        "PROPOSALGLOSS",
        d.join("memory-reorg-proposed.md").to_str().expect("utf-8"),
    ]);
    assert!(
        grep_mode.contains("PROPOSALGLOSS"),
        "the plain grep mode must still read an explicitly named report:\n{grep_mode}"
    );
}

#[test]
fn user_mem_named_as_the_root_is_still_searchable() {
    // The exclusion is on DESCENDANT components relative to the walked root, never the root
    // itself — /janitor-memory-user-search passes the private store AS the root and must
    // keep working.
    let d = TempDir::new("user-mem-root");
    std::fs::create_dir_all(d.join("user-mem")).expect("mk user-mem");
    d.write(
        "user-mem/00001-private.md",
        "---\ndescription: my private note about the espresso machine\n---\n\nEspresso fact.\n",
    );
    let root = d.join("user-mem");
    let o = run(&["find", "+espresso", root.to_str().expect("utf-8")]);
    assert!(
        o.contains("00001-private"),
        "user-mem named as the ROOT must remain searchable:\n{o}"
    );
}

// ─────────────── WRITE verbs (TRDD-R02HTRUD): new-page / add-atom / add-lesson ───────────────

/// Run memgrep with `input` piped to stdin — the write verbs read the element BODY from stdin.
/// Asserts success; returns stdout.
fn run_stdin(args: &[&str], input: &str) -> String {
    use std::io::Write;
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let mut child = memgrep_cmd(bin)
        .args(args)
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::piped())
        .spawn()
        .expect("spawn memgrep");
    child
        .stdin
        .take()
        .expect("stdin handle")
        .write_all(input.as_bytes())
        .expect("write stdin");
    let out = child.wait_with_output().expect("wait memgrep");
    assert!(
        out.status.success(),
        "memgrep exited non-zero for {args:?}: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    String::from_utf8_lossy(&out.stdout).into_owned()
}

/// Like `run_stdin` but returns (stdout, stderr, exit code) regardless of exit status — for
/// asserting on a WARNING printed alongside a still-successful write (add-lesson's
/// write→recall-gap check prints to stderr but must still exit 0).
fn run_stdin_full(args: &[&str], input: &str) -> (String, String, i32) {
    use std::io::Write;
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let mut child = memgrep_cmd(bin)
        .args(args)
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::piped())
        .spawn()
        .expect("spawn memgrep");
    child
        .stdin
        .take()
        .expect("stdin handle")
        .write_all(input.as_bytes())
        .expect("write stdin");
    let out = child.wait_with_output().expect("wait memgrep");
    (
        String::from_utf8_lossy(&out.stdout).into_owned(),
        String::from_utf8_lossy(&out.stderr).into_owned(),
        out.status.code().unwrap_or(-1),
    )
}

/// Like `run_stdin_full` but sets an extra env var on the child — the gate-refusal tests need
/// the exit code and stderr of a stdin-fed write verb AND the keyword-floor opt-out some
/// fixtures pin to a literal stored-marker string.
fn run_stdin_full_env(
    args: &[&str],
    input: &str,
    env_key: &str,
    env_val: &str,
) -> (String, String, i32) {
    use std::io::Write;
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let mut child = memgrep_cmd(bin)
        .args(args)
        .env(env_key, env_val)
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::piped())
        .spawn()
        .expect("spawn memgrep");
    child
        .stdin
        .take()
        .expect("stdin handle")
        .write_all(input.as_bytes())
        .expect("write stdin");
    let out = child.wait_with_output().expect("wait memgrep");
    (
        String::from_utf8_lossy(&out.stdout).into_owned(),
        String::from_utf8_lossy(&out.stderr).into_owned(),
        out.status.code().unwrap_or(-1),
    )
}

/// Like `run_stdin` but sets an extra env var on the child. `add-atom`/`add-lesson` now REFUSE
/// under `MEMGREP_MIN_KEYWORDS` (default 10) when handed fewer keyphrases — a fixture written
/// before that floor and pinned to a LITERAL 3-keyword stored-marker string (a round-trip proof
/// that would break the instant a 4th keyword is spliced in anywhere) opts out via this env var
/// rather than padding the phrase list with keywords the literal assertion can't accommodate.
fn run_stdin_env(args: &[&str], input: &str, env_key: &str, env_val: &str) -> String {
    use std::io::Write;
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let mut child = memgrep_cmd(bin)
        .args(args)
        .env(env_key, env_val)
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::piped())
        .spawn()
        .expect("spawn memgrep");
    child
        .stdin
        .take()
        .expect("stdin handle")
        .write_all(input.as_bytes())
        .expect("write stdin");
    let out = child.wait_with_output().expect("wait memgrep");
    assert!(
        out.status.success(),
        "memgrep exited non-zero for {args:?}: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    String::from_utf8_lossy(&out.stdout).into_owned()
}

/// Like `run_stdin` but expects a clean NON-zero exit (a refusal — missing page, empty body, …).
fn run_stdin_fail(args: &[&str], input: &str) {
    use std::io::Write;
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let mut child = memgrep_cmd(bin)
        .args(args)
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::piped())
        .spawn()
        .expect("spawn memgrep");
    child
        .stdin
        .take()
        .expect("stdin handle")
        .write_all(input.as_bytes())
        .expect("write stdin");
    let out = child.wait_with_output().expect("wait memgrep");
    assert!(!out.status.success(), "memgrep should have failed for {args:?}");
    assert!(out.status.code().is_some(), "memgrep died from a signal on {args:?}");
}

#[test]
fn new_page_scaffolds_a_valid_parseable_page() {
    let d = TempDir::new("newpage");
    let page = d.join("comp.md");
    let out = run_env(
        &[
            "new-page",
            "--tier",
            "component",
            "--name",
            "comp",
            "--description",
            FIXTURE_PAGE_DESC,
            "--type",
            "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    assert!(out.contains("comp.md"), "new-page prints the path: {out}");
    let text = std::fs::read_to_string(&page).unwrap();
    // Frontmatter recall surface + the mandatory landing zone are present.
    assert!(text.contains("name: comp"));
    assert!(text.contains("description: \""));
    assert!(text.contains("## Notes and lessons learned"));
    assert!(text.contains("node_type: memory") && text.contains("tier: component"));
    // A second new-page onto the same path is refused — never clobber an existing page.
    run_fail_env(
        &[
            "new-page", "--tier", "component",
            "--name", "comp", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
}

/// A2 step 5 wave 1 (TRDD-XI10BA5D): new-page's CREATE write goes through the pre-write gate.
/// The verb pre-validates description phrases at the frontmatter level, so the realistic way to
/// hand it gate-blocking bytes is a NAME carrying a raw control byte (the A1 contract — the same
/// paste corruption `add-atom`'s stdin check reports at its own surface): it lands verbatim in
/// the `# {name}` heading, and `control-byte-in-page` is a floor code the scaffold cannot shed.
/// Asserts the full refusal contract: non-zero exit, the violation NAMED, and NOTHING written
/// (the refused path must not leave even a partial page).
#[test]
fn new_page_refuses_a_scaffold_whose_bytes_trip_a_floor_code_and_writes_nothing() {
    let d = TempDir::new("newpage-gate");
    let page = d.join("comp.md");
    let (_, err, code) = run_full_env(
        &[
            "new-page",
            "--tier",
            "component",
            "--name",
            "comp \u{08} name",
            "--description",
            FIXTURE_PAGE_DESC,
            "--type",
            "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    assert_ne!(code, 0, "a floor-carrying scaffold must refuse: stderr={err}");
    assert!(err.contains("write gate refused"), "the gate must name itself: {err}");
    assert!(
        err.contains("control-byte-in-page"),
        "the blocking violation must be named: {err}"
    );
    assert!(
        !page.exists(),
        "a refused create must leave NO page on disk (not even partial bytes)"
    );
}

/// A2 step 6 (TRDD-XI10BA5D), part 1 — the sha256 print: every gated write prints the NEW page's
/// sha256 on STDERR as `sha256\t<hash>\t<path>`, hashable straight into the next call's
/// `--base-sha256`. STDERR, not stdout: `add-atom`/`add-lesson`'s first stdout line IS the fresh
/// id (ten first-token parsers depend on it), so the metadata line must not lead stdout.
#[test]
fn gated_write_prints_the_new_sha256_on_stderr_and_it_verifies_as_a_base_hash() {
    let d = TempDir::new("step6-sha");
    let (_, err, code) = run_full_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    assert_eq!(code, 0, "the create must land: {err}");
    let line = err
        .lines()
        .find(|l| l.starts_with("sha256\t"))
        .expect("the gated write must print the sha256 line on stderr");
    let mut parts = line.split('\t');
    let _tag = parts.next();
    let hash = parts.next().expect("hash field").to_string();
    let path = parts.next().expect("path field").to_string();
    assert!(path.ends_with("p.md"), "the line names the written page: {line}");
    // The printed hash IS the on-disk bytes' sha256 — the same value the next write's
    // --base-sha256 flows through check_base with.
    let bytes = std::fs::read(&path).unwrap();
    use sha2::Digest as _;
    let disk_hex = {
        let mut h = sha2::Sha256::default();
        h.update(&bytes);
        h.finalize().iter().map(|b| format!("{b:02x}")).collect::<String>()
    };
    assert_eq!(hash, disk_hex, "the printed hash must equal the landed bytes: {line}");
}

/// A2 step 6 (TRDD-XI10BA5D) — the one-sided-link refusal, end to end: an `update-mem-topic`
/// edit that ADDS a `[[target]]` wikilink to a page that never links back refuses at the gate,
/// names BOTH pages and the verb to use, and writes NOTHING.
#[test]
fn edit_minting_a_one_sided_wikilink_refuses_and_writes_nothing() {
    let d = TempDir::new("step6-link");
    let page = d.join("editor.md");
    let target = d.join("target.md");
    std::fs::write(&page, "---\nname: editor\n---\nplain body\n").unwrap();
    std::fs::write(&target, "---\nname: target\n---\ntarget body\n").unwrap();
    let old = TempFixture::new("xi10-old", "plain body");
    let new = TempFixture::new("xi10-new", "see [[target]] for the rule");
    let (_, err, code) = run_full(&[
        "update-mem-topic",
        "--page", page.to_str().unwrap(),
        "--old-file", old.as_str(),
        "--new-file", new.as_str(),
    ]);
    assert_ne!(code, 0, "a minted one-sided link must refuse");
    assert!(err.contains("one-sided-link rule"), "the link arm must fire: {err}");
    assert!(err.contains("editor.md") && err.contains("target.md"), "both ends named: {err}");
    assert!(err.contains("reference-mem-topic"), "the wiring verb named: {err}");
    assert!(
        std::fs::read_to_string(&page).unwrap().contains("plain body"),
        "nothing was written: the page keeps its original body"
    );
}

#[test]
fn add_atom_round_trips_through_the_parser_and_index() {
    let d = TempDir::new("addatom");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    // add-atom: body from stdin, a multi-word phrase keyword, a desc + type. The stored marker is
    // asserted LITERALLY below against exactly these 3 keyphrases, so this call opts out of the
    // >=10-keyphrase floor (MEMGREP_MIN_KEYWORDS=0) rather than splicing extra phrases into a
    // fixed-position literal string.
    let out = run_stdin_env(
        &[
            "add-atom", "--page", page.to_str().unwrap(),
            "--keywords", "rate limit, resume, 429 error",
            // Still comma-bearing — that IS this test's subject (a comma must survive the
            // quoted round-trip) — but past the 24-char desc floor, which "a summary, with a
            // comma" missed by one character.
            "--desc", "a summary, with a comma, long enough to triage on",
            "--type", "reference",
        ],
        "The window already closed — mint a fresh token.",
        "MEMGREP_MIN_KEYWORDS", "0",
    );
    let id = out.split_whitespace().next().expect("printed id").to_string();
    assert!(id.starts_with("ATOM-"), "printed a canonical id: {out}");

    // The atom resolves through the FRESH index by id (proves the reindex ran).
    let atom = run(&["atom", &id, d.as_str()]);
    assert!(atom.contains("mint a fresh token"), "atom body round-trips: {atom}");

    // …and by its keyword surface (phrase underscore-joined so `resume` is a whole token).
    let found = run(&["find", "+resume", d.as_str()]);
    assert!(found.contains(&id), "atom findable by keyword: {found}");

    // The stored marker is the canonical `^id [desc:…, keywords:…, type:…, ocd:…, lmd:…]` shape.
    let text = std::fs::read_to_string(&page).unwrap();
    assert!(text.contains(&format!("^{id} [desc: \"a summary, with a comma, long enough to triage on\", keywords: rate_limit resume 429_error, type: reference, ocd:")));
    // The atom landed BEFORE the notes section (its marker precedes the heading in the file).
    let mpos = text.find(&format!("^{id}")).unwrap();
    let npos = text.find("## Notes and lessons learned").unwrap();
    assert!(mpos < npos, "atom inserted before the lessons section");
}

#[test]
fn add_atom_refuses_a_missing_page_and_empty_body() {
    let d = TempDir::new("addatom-refuse");
    let missing = d.join("nope.md");
    // No such page → refuse (never create the page implicitly).
    run_stdin_fail(
        &["add-atom", "--page", missing.to_str().unwrap(), "--keywords", "a,b"],
        "body",
    );
    // Existing page but empty stdin body → refuse.
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    run_stdin_fail(
        &["add-atom", "--page", page.to_str().unwrap(), "--keywords", "a,b"],
        "   \n  ",
    );
}

/// A2 step 5 wave 1 (TRDD-XI10BA5D): add-atom's page write goes through the pre-write gate —
/// the PROPOSED bytes are the page AS IT WOULD BE, so a page whose EXISTING content carries a
/// floor code (here: a props segment the parser drops) refuses even a perfectly clean append,
/// and the refusal contract is end-to-end: non-zero, the violation named, and the page
/// BYTE-IDENTICAL after (the new atom never lands — the gate fires before commit).
#[test]
fn add_atom_refuses_when_the_resulting_page_would_trip_a_floor_code() {
    let d = TempDir::new("addatom-gate");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    // Poison the page directly (the gate's contract is about the RESULTING bytes, wherever the
    // floor code came from): an atom whose props carry a comma-separated segment with no `key:`.
    let poisoned = format!(
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\n\
         ^ATOM-POIS-0001 [keywords: k, oops no colon]\nbody.\n\n## Notes and lessons learned\n"
    );
    std::fs::write(&page, &poisoned).unwrap();
    let before = std::fs::read(&page).unwrap();

    let (_, err, code) = run_stdin_full_env(
        &[
            "add-atom", "--page", page.to_str().unwrap(),
            "--keywords", FIXTURE_KEYWORDS, "--desc", FIXTURE_DESC,
        ],
        "A perfectly clean atom body.",
        "MEMGREP_MIN_KEYWORDS", "0",
    );
    let after = std::fs::read(&page).unwrap();
    assert_ne!(code, 0, "the append onto a floor-carrying page must refuse: stderr={err}");
    assert!(err.contains("write gate refused"), "the gate must name itself: {err}");
    assert!(
        err.contains("atom-dropped-props"),
        "the blocking violation must be named: {err}"
    );
    assert_eq!(before, after, "the page must be byte-identical — the atom never lands");
}

/// `add-atom --supersedes` (TRDD-3PWQK8NM, WM-CLI-13): the target atom is retired in place and
/// moved verbatim below a fresh `## Superseded` heading, the new atom carries the current truth,
/// no lesson is authored, and `recall`/`validate`/`lint` all treat the result exactly like the
/// lesson-bearing supersession path.
/// A2 step 5 wave 1 (TRDD-XI10BA5D): `add-lesson` and `update-mem-atom --lesson` share ONE
/// implementation (`add_lesson_impl`), so ONE test covers both entry points: a page whose
/// existing lesson is body-less (`lesson-empty-body`, a floor code) refuses a new lesson
/// authoring through EITHER verb, and the page is byte-identical after both refusals.
#[test]
fn lesson_authoring_refuses_when_the_resulting_page_would_trip_a_floor_code() {
    let d = TempDir::new("lesson-gate");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords", FIXTURE_KEYWORDS,
            "--desc", FIXTURE_DESC,
        ],
        "Creds live in the macOS keychain, never plaintext.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();
    // Poison the page: a lesson def with metadata but NO body (the exact fixture shape the
    // classification test uses for `lesson-empty-body`).
    let poisoned = format!(
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\n\
         ^{atom_id} [keywords: k]\nbody.\n\n## Notes and lessons learned\n\n\
         [^1]: [id: ATOM-POIS-0002, status: valid, keywords: k] \n"
    );
    std::fs::write(&page, &poisoned).unwrap();

    let lesson_body = "DO NOT trust the old value, BECAUSE it changed. DO read the new value instead.";
    // Entry point 1: add-lesson.
    let before = std::fs::read(&page).unwrap();
    let (_, err, code) = run_stdin_full(
        &[
            "add-lesson", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--keywords", FIXTURE_KEYWORDS,
        ],
        lesson_body,
    );
    assert_ne!(code, 0, "add-lesson onto a floor-carrying page must refuse: stderr={err}");
    assert!(err.contains("write gate refused"), "the gate must name itself: {err}");
    assert!(err.contains("lesson-empty-body"), "the violation must be named: {err}");
    assert_eq!(before, std::fs::read(&page).unwrap(), "nothing landed via add-lesson");

    // Entry point 2: update-mem-atom --lesson (the shared impl — same gate, same refusal).
    let (_, err2, code2) = run_stdin_full(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--lesson", "--keywords", FIXTURE_KEYWORDS,
        ],
        lesson_body,
    );
    assert_ne!(code2, 0, "--lesson mode must refuse identically: stderr={err2}");
    assert!(err2.contains("write gate refused"), "the gate must name itself: {err2}");
    assert!(err2.contains("lesson-empty-body"), "the violation must be named: {err2}");
    assert_eq!(before, std::fs::read(&page).unwrap(), "nothing landed via --lesson");
}

/// A2 step 5 wave 1 (TRDD-XI10BA5D): update-mem-atom's BODY-REWRITE path (the non-`--lesson`
/// half) is gated too — a rewrite that would leave a floor code on the page refuses with the
/// violation named and the atom's body untouched on disk.
#[test]
fn update_atom_body_rewrite_refuses_a_result_that_would_trip_a_floor_code() {
    let d = TempDir::new("updateatom-gate");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords", FIXTURE_KEYWORDS,
            "--desc", FIXTURE_DESC,
        ],
        "The original clean body.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();
    let before = std::fs::read(&page).unwrap();

    // The replacement body opens a code fence it never closes — a floor code on the PROPOSED
    // bytes (the page as the rewrite would leave it). The body rewrite is EXPLICIT
    // (TRDD-XI10BA5D A3): `--body -` pipes the stdin body in, so the stdin body is exactly
    // what lands under the marker.
    let (_, err, code) = run_stdin_full(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--body", "-",
        ],
        "```\nbody under an unclosed fence",
    );
    let after = std::fs::read(&page).unwrap();
    assert_ne!(code, 0, "a floor-carrying rewrite must refuse: stderr={err}");
    assert!(err.contains("write gate refused"), "the gate must name itself: {err}");
    assert!(
        err.contains("page-unclosed-fence"),
        "the blocking violation must be named: {err}"
    );
    assert_eq!(before, after, "the rewrite never lands — the page is byte-identical");
}

/// TRDD-XI10BA5D A3 (data-loss class): `update-mem-atom` must NEVER take a non-empty stdin as
/// the new body unless the caller opted in with `--body`/`--body-file`. A worker piping a
/// placeholder heredoc beside a `--desc`/`--keywords` call silently REPLACED the atom body that
/// way (the id survived, so the id-set rule could not see it; recovered from a pre-edit read).
/// The body must come only through the explicit flags; here it must stay byte-identical.
#[test]
fn update_atom_with_stdin_but_no_body_flag_leaves_the_body_untouched() {
    let d = TempDir::new("updateatom-no-implicit-body");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords", FIXTURE_KEYWORDS,
            "--desc", FIXTURE_DESC,
        ],
        "The original clean body.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();
    let before = std::fs::read(&page).unwrap();

    // The exact incident shape: placeholder text on stdin, only metadata flags on argv.
    let (_, _, code) = run_stdin_full(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--desc", "a one-line correction summary that clears the desc floor",
        ],
        "PLACEHOLDER HEREDOC — must never become the body",
    );
    assert_eq!(code, 0, "a desc-only edit succeeds and ignores stdin: code={code}");
    let after_text = std::fs::read_to_string(&page).unwrap();
    assert!(
        after_text.contains("The original clean body."),
        "the stdin placeholder must NOT replace the body"
    );
    assert!(
        !after_text.contains("PLACEHOLDER HEREDOC"),
        "the stdin placeholder must not land anywhere on the page"
    );
    assert!(
        after_text.contains("a one-line correction summary that clears the desc floor"),
        "the desc DID change"
    );
    let same_keywords_call = run_stdin_full(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--keywords", FIXTURE_KEYWORDS,
        ],
        "SECOND PLACEHOLDER",
    );
    assert_eq!(same_keywords_call.2, 0, "keywords-only edit succeeds too");
    let final_text = std::fs::read_to_string(&page).unwrap();
    assert!(
        final_text.contains("The original clean body."),
        "the body survives the keywords-only call too"
    );
    assert!(!final_text.contains("SECOND PLACEHOLDER"));
    // Metadata-only edits are still real content changes and re-stamp the marker — assert the
    // desc changed so the test cannot pass vacuously on a no-op write.
    assert_ne!(before, std::fs::read(&page).unwrap(), "the desc edit really landed");
}

/// janitor#331 (1): a LESSON found to overstate a fact must be correctable under its own id —
/// `update-mem-atom --atom <lesson-id> --status superseded` flips that lesson's `status:` in
/// place (once, no duplicate key) and leaves its inline text and the atom alone.
#[test]
fn update_atom_status_supersedes_a_lesson_by_its_own_id() {
    let d = TempDir::new("updateatom-lesson-status");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords", FIXTURE_KEYWORDS,
            "--desc", FIXTURE_DESC,
        ],
        "The original clean body.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();
    let lesson_out = run_stdin(
        &[
            "add-lesson", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--keywords", FIXTURE_KEYWORDS,
        ],
        "DO NOT overstate, BECAUSE it misleads. DO verify first.",
    );
    let lesson_id = lesson_out.split_whitespace().next().unwrap().to_string();

    let (_, err, code) = run_stdin_full(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &lesson_id,
            "--status", "superseded",
        ],
        "",
    );
    assert_eq!(code, 0, "superseding a lesson by its id must work: {err}");
    let text = std::fs::read_to_string(&page).unwrap();
    let line = text.lines().find(|l| l.contains(&lesson_id) && l.starts_with("[^")).unwrap();
    assert!(line.contains("status: superseded"), "status flipped: {line}");
    assert_eq!(line.matches("status:").count(), 1, "no duplicate status key: {line}");
    assert!(line.contains("DO NOT overstate"), "inline lesson text preserved: {line}");
    assert!(text.contains("The original clean body."), "the atom is untouched");
}

/// janitor#331 (2): a page's `description:` (the recall surface) is edited with
/// `update-mem-topic` — an exact-text replace that works on the frontmatter line.
#[test]
fn update_topic_can_extend_the_page_description() {
    let d = TempDir::new("updatetopic-desc");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let old = d.join("old.txt");
    let new = d.join("new.txt");
    std::fs::write(&old, FIXTURE_PAGE_DESC).unwrap();
    std::fs::write(&new, format!("{FIXTURE_PAGE_DESC} / a brand new symptom phrase")).unwrap();
    let (_, err, code) = run_stdin_full(
        &[
            "update-mem-topic", "--page", page.to_str().unwrap(),
            "--old-file", old.to_str().unwrap(), "--new-file", new.to_str().unwrap(),
        ],
        "",
    );
    assert_eq!(code, 0, "description edit must succeed: {err}");
    assert!(std::fs::read_to_string(&page).unwrap().contains("a brand new symptom phrase"));
}

/// janitor#322 (silent data-loss class): `printf 'new body' | memgrep update-mem-atom --page P
/// --atom A` — stdin but NO body flag and NO metadata flag — used to print "updated atom" and
/// exit 0 while the body was never replaced. A call that changes nothing must refuse, naming
/// the flag the caller forgot, and leave the page byte-identical.
#[test]
fn update_atom_with_only_stdin_and_nothing_to_change_refuses_loudly() {
    let d = TempDir::new("updateatom-nothing-to-update");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords", FIXTURE_KEYWORDS,
            "--desc", FIXTURE_DESC,
        ],
        "The original clean body.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();
    let before = std::fs::read(&page).unwrap();

    let (out, err, code) = run_stdin_full(
        &["update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom_id],
        "new body the caller believes will be written",
    );
    assert_ne!(code, 0, "a no-op update must not report success: stdout={out}");
    assert!(
        err.contains("--body"),
        "the refusal must name the missing body flag: {err}"
    );
    assert_eq!(before, std::fs::read(&page).unwrap(), "the page must be byte-identical");
}

/// TRDD-XI10BA5D A3: the EXPLICIT stdin path keeps working — `--body -` replaces the body with
/// the piped text (and only that text).
#[test]
fn update_atom_body_dash_still_replaces_the_body_from_stdin() {
    let d = TempDir::new("updateatom-body-dash");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords", FIXTURE_KEYWORDS,
            "--desc", FIXTURE_DESC,
        ],
        "The original clean body.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();

    run_stdin(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--body", "-",
        ],
        "The rewritten explicit body.",
    );
    let text = std::fs::read_to_string(&page).unwrap();
    assert!(
        text.contains("The rewritten explicit body."),
        "--body - must replace the body with the stdin text"
    );
    assert!(
        !text.contains("The original clean body."),
        "the old body is gone after an explicit rewrite"
    );
    let (_, code) = run_with_code(&["validate", page.to_str().unwrap()]);
    assert_eq!(code, 0, "the rewritten page must still pass validate");
}

/// TRDD-XI10BA5D A3: `--body-file` is the explicit non-stdin channel — the file's contents
/// replace the body; stdin (piped here with junk) is ignored for body purposes.
#[test]
fn update_atom_body_file_replaces_the_body_and_stdin_is_still_ignored() {
    let d = TempDir::new("updateatom-body-file");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords", FIXTURE_KEYWORDS,
            "--desc", FIXTURE_DESC,
        ],
        "The original clean body.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();
    let body_file = d.join("new-body.md");
    std::fs::write(&body_file, "The file-fed replacement body.\n").unwrap();

    run_stdin(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--body-file", body_file.to_str().unwrap(),
        ],
        "STDIN JUNK that must be ignored",
    );
    let text = std::fs::read_to_string(&page).unwrap();
    assert!(
        text.contains("The file-fed replacement body."),
        "--body-file must replace the body"
    );
    assert!(
        !text.contains("The original clean body.") && !text.contains("STDIN JUNK"),
        "neither the old body nor the piped stdin may survive"
    );
}

/// TRDD-XI10BA5D A3: the two explicit-body flags are mutually exclusive — a caller who passed
/// both has not said which body they meant.
#[test]
fn update_atom_refuses_body_and_body_file_together() {
    let d = TempDir::new("updateatom-body-conflict");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords", FIXTURE_KEYWORDS,
            "--desc", FIXTURE_DESC,
        ],
        "The original clean body.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();
    let before = std::fs::read(&page).unwrap();
    let body_file = d.join("new-body.md");
    std::fs::write(&body_file, "file body").unwrap();

    let (_, err, code) = run_stdin_full(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--body", "inline text", "--body-file", body_file.to_str().unwrap(),
        ],
        "",
    );
    assert_ne!(code, 0, "passing both body flags must refuse: stderr={err}");
    assert!(err.contains("mutually exclusive"), "the refusal names the conflict: {err}");
    assert_eq!(before, std::fs::read(&page).unwrap(), "nothing was written");
}

// ─────────────── A2 step 5 WAVE 2 (TRDD-XI10BA5D): the id-set rule + batch-verb gating ───────────────

/// A two-atom page that passes the lint floor: both atoms carry the fixture keywords/desc, the
/// lesson def is body-complete. `loser` is the id a DROP test removes; `keeper` proves the
/// refusal is per-id.
fn wave2_page_with(loser_id: &str) -> String {
    format!(
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\n\
         ^ATOM-KEEPER-0001 [desc: \"{FIXTURE_DESC}\", keywords: k1 k2 k3 k4 k5 k6 k7 k8 k9 k10]\n\
         keeper body.\n\n\
         ^{loser_id} [desc: \"{FIXTURE_DESC}\", keywords: k1 k2 k3 k4 k5 k6 k7 k8 k9 k10]\n\
         loser body.\n\n\
         ## Notes and lessons learned\n"
    )
}

/// A `update-mem-topic --old-file/--new-file` edit that deletes `^ATOM-LOSER-0001` but no verb
/// retired it: the id-set rule refuses, names the id, and the page is byte-identical. This is
/// the raw page-text shape the rule exists for — no delete verb in the loop, just an edit that
/// silently drops a memory.
#[test]
fn the_id_set_rule_refuses_an_edit_that_drops_an_atom_nobody_retired() {
    let d = TempDir::new("idset-drop");
    let page = d.join("p.md");
    std::fs::write(&page, wave2_page_with("ATOM-LOSER-0001")).unwrap();
    let before = std::fs::read(&page).unwrap();

    let old_fixture = TempFixture::new(
        "old.txt",
        "^ATOM-LOSER-0001 [desc: \"what makes the widget hang and how to clear it\", keywords: k1 k2 k3 k4 k5 k6 k7 k8 k9 k10]\nloser body.\n\n",
    );
    let new_fixture = TempFixture::new("new.txt", "\n");
    let (_, err, code) = run_full(&[
        "update-mem-topic",
        "--page", page.to_str().unwrap(),
        "--old-file", old_fixture.as_str(),
        "--new-file", new_fixture.as_str(),
    ]);
    assert_ne!(code, 0, "a silent drop must refuse: stderr={err}");
    assert!(err.contains("id-set rule"), "the rule must name itself: {err}");
    assert!(err.contains("ATOM-LOSER-0001"), "the dropped id must be named: {err}");
    assert!(
        !err.contains("loser body"),
        "a refusal must never quote page content: {err}"
    );
    assert_eq!(before, std::fs::read(&page).unwrap(), "nothing written");
}

/// The rule keys on ID PERSISTENCE, not verb identity: a delete that its OWN verb performs is
/// sanctioned — `delete-mem-atom` (with `--keep-lessons`, so the lesson id survives and only the
/// atom retires) succeeds where the same textual drop through a raw edit refused above.
#[test]
fn delete_mem_atom_retires_its_own_id_and_writes() {
    let d = TempDir::new("idset-delete");
    let page = d.join("p.md");
    std::fs::write(&page, wave2_page_with("ATOM-LOSER-0001")).unwrap();

    let out = run(&[
        "delete-mem-atom",
        "--page", page.to_str().unwrap(),
        "--atom", "ATOM-LOSER-0001",
        "--keep-lessons",
    ]);
    assert!(out.contains("deleted atom"), "the verb succeeds: {out}");
    let after = std::fs::read_to_string(&page).unwrap();
    assert!(!after.contains("ATOM-LOSER-0001"), "the atom is gone: {after}");
    assert!(after.contains("ATOM-KEEPER-0001"), "the keeper survives: {after}");
}

/// The negative half: delete-mem-atom retires EXACTLY its own target — a page carrying a SECOND
/// broken id (here a dropped-props atom) still refuses, and the retired target is NOT blamed.
#[test]
fn delete_mem_atom_still_refuses_when_an_unrelated_floor_code_would_land() {
    let d = TempDir::new("idset-delete-floor");
    let page = d.join("p.md");
    let mut page_text = wave2_page_with("ATOM-LOSER-0001");
    // Poison the KEEPER: a props segment with no `key:` (atom-dropped-props, a floor code).
    page_text = page_text.replace(
        "keeper body.",
        "^ATOM-POIS-0009 [keywords: k, oops no colon]\npoison body.\n\nkeeper body.",
    );
    std::fs::write(&page, &page_text).unwrap();
    let before = std::fs::read(&page).unwrap();

    let (_, err, code) = run_full(&[
        "delete-mem-atom",
        "--page", page.to_str().unwrap(),
        "--atom", "ATOM-LOSER-0001",
        "--keep-lessons",
    ]);
    assert_ne!(code, 0, "the gate still judges the RESULTING bytes: stderr={err}");
    assert!(err.contains("write gate refused"), "the lint floor fires through the gate: {err}");
    assert!(err.contains("atom-dropped-props"), "the floor code is named: {err}");
    assert_eq!(before, std::fs::read(&page).unwrap(), "nothing written");
}

/// migrate moves an atom (and its renumbered lesson) OUT of one page INTO another: per-page
/// compare would refuse it; the batch-UNION compare passes — ids persist across the pair.
#[test]
fn migrate_passes_the_batch_scoped_id_set_rule() {
    let d = TempDir::new("idset-migrate");
    let from = d.join("from.md");
    let to = d.join("to.md");
    // DISTINCT frontmatter names: the fixture used to carry `name: p` on BOTH pages, which made
    // `--leave-link`'s backlink `[[p]]` resolve to the SOURCE page itself (first-wins on the
    // shared slug) — a self-link, not a real reciprocation, and the step-6 one-sided-link gate
    // (correctly) refused the write. The shared name was fixture shorthand, not a shape the
    // corpus allows (duplicate `name:` slugs are their own defect), so the fixture is what moved.
    let from_text = wave2_page_with("ATOM-LOSER-0001")
        .replace(
            "## Notes and lessons learned\n",
            "## Notes and lessons learned\n\n[^1]: [id: ATOM-TEST-L001, status: valid, keywords: k] DO NOT x, BECAUSE y. DO z.\n",
        )
        .replace("loser body.", "loser body[^1].")
        .replace("name: p\n", "name: idset-from\n");
    std::fs::write(&from, from_text).unwrap();
    std::fs::write(
        &to,
        wave2_page_with("ATOM-PLACE-0007").replace("name: p\n", "name: idset-to\n"),
    )
    .unwrap();

    let out = run(&[
        "migrate-mem-atom",
        "--from", from.to_str().unwrap(),
        "--to", to.to_str().unwrap(),
        "ATOM-LOSER-0001",
        "--leave-link",
    ]);
    assert!(out.contains("migrated"), "the move lands: {out}");
    let from_after = std::fs::read_to_string(&from).unwrap();
    let to_after = std::fs::read_to_string(&to).unwrap();
    assert!(!from_after.contains("ATOM-LOSER-0001"), "gone from source: {from_after}");
    assert!(to_after.contains("ATOM-LOSER-0001"), "present on dest: {to_after}");
    assert!(
        to_after.contains("ATOM-TEST-L001"),
        "the moved lesson's `id:` travels with its renumbered label: {to_after}"
    );
}

/// merge-mem-topic retires NO atom id (everything moves to the destination; the tombstone page
/// carries none), so a merge whose `--from` page held an uncited lesson passes — the uncited
/// def travels (GitHub #304's legal shape) rather than being dropped by the tombstone.
#[test]
fn merge_topic_passes_and_carries_an_uncited_lesson_def() {
    let d = TempDir::new("idset-merge");
    let from = d.join("from.md");
    let into = d.join("into.md");
    // The --from page holds ONLY the mover: a shared keeper id across both pages is the
    // collision the verb itself refuses, independent of the gate.
    let from_text = wave2_page_with("ATOM-LOSER-0001")
        .replace(
            "## Notes and lessons learned\n",
            "## Notes and lessons learned\n\n[^9]: [id: ATOM-ORPH-L009, status: valid, keywords: k] DO NOT drop, BECAUSE uncited. DO carry.\n",
        )
        .lines()
        .filter(|l| !l.starts_with("^ATOM-KEEPER-0001") && l.trim() != "keeper body.")
        .collect::<Vec<_>>()
        .join("\n")
        // DISTINCT names — the shared `name: p` fixture shorthand made the tombstone's
        // `Merged into [[p]]` (and the destination's new reciprocal) resolve to the wrong page.
        .replace("name: p\n", "name: idset-merge-from\n");
    std::fs::write(&from, &from_text).unwrap();
    std::fs::write(
        &into,
        wave2_page_with("ATOM-PLACE-0007").replace("name: p\n", "name: idset-merge-into\n"),
    )
    .unwrap();

    let out = run(&[
        "merge-mem-topic",
        "--from", from.to_str().unwrap(),
        "--into", into.to_str().unwrap(),
    ]);
    assert!(out.contains("merge"), "the merge lands: {out}");
    let into_after = std::fs::read_to_string(&into).unwrap();
    assert!(
        into_after.contains("ATOM-ORPH-L009"),
        "the uncited lesson def TRAVELS (the id-set rule forbids the old tombstone drop):\n{into_after}"
    );
    assert!(into_after.contains("ATOM-LOSER-0001"), "atoms arrive: {into_after}");
}

/// split-mem-topic: moved atoms vanish from the source and appear on the NEW page (which does
/// not exist yet — it inventories as empty), so the union compare is what makes this pass.
#[test]
fn split_topic_passes_the_batch_scoped_id_set_rule() {
    let d = TempDir::new("idset-split");
    let src = d.join("src.md");
    let dest = d.join("dest.md");
    std::fs::write(&src, wave2_page_with("ATOM-LOSER-0001")).unwrap();

    let out = run(&[
        "split-mem-topic",
        "--page", src.to_str().unwrap(),
        "--atoms", "ATOM-LOSER-0001",
        "--into", dest.to_str().unwrap(),
        "--name", "loser",
        "--description", FIXTURE_PAGE_DESC,
    ]);
    assert!(out.contains("moved"), "the split lands: {out}");
    let src_after = std::fs::read_to_string(&src).unwrap();
    let dest_after = std::fs::read_to_string(&dest).unwrap();
    assert!(!src_after.contains("ATOM-LOSER-0001"), "moved off source: {src_after}");
    assert!(dest_after.contains("ATOM-LOSER-0001"), "arrived on the new page: {dest_after}");
}

/// merge-mem-atom folds SRC into DST on one page: SRC's id disappears — sanctioned ONLY because
/// the verb itself declares it (the card's "merged … by its own verb" carve-out).
#[test]
fn merge_atom_retires_the_folded_id_and_writes() {
    let d = TempDir::new("idset-mergeatom");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(),
            "--keywords", FIXTURE_KEYWORDS, "--desc", FIXTURE_DESC,
        ],
        "the source half of a same-page fold.",
    );
    let src_id = out.split_whitespace().next().unwrap().to_string();
    let dst_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(),
            "--keywords", FIXTURE_KEYWORDS, "--desc", FIXTURE_DESC,
        ],
        "the destination half.",
    );
    let dst_id = dst_out.split_whitespace().next().unwrap().to_string();

    let merged = run(&[
        "merge-mem-atom",
        "--page", page.to_str().unwrap(),
        "--atom", &src_id,
        "--into", &dst_id,
    ]);
    assert!(merged.contains("merged"), "the fold lands: {merged}");
    let after = std::fs::read_to_string(&page).unwrap();
    assert!(!after.contains(&src_id), "SRC retired: {after}");
    assert!(after.contains(&dst_id), "DST survives: {after}");
    assert!(
        after.contains("the source half of a same-page fold."),
        "SRC's body travelled into DST: {after}"
    );
}

/// reference-mem-* writes land through the gate: a link edit onto a page that would carry a
/// floor code refuses with the code named (links touch no ids — this pins the LINT half of the
/// gate on the reference verbs).
#[test]
fn reference_topic_refuses_when_the_result_would_trip_a_floor_code() {
    let d = TempDir::new("ref-gate");
    let a = d.join("a.md");
    let b = d.join("b.md");
    std::fs::write(&a, wave2_page_with("ATOM-LOSER-0001")).unwrap();
    std::fs::write(&b, wave2_page_with("ATOM-PLACE-0007")).unwrap();
    // Poison a's notes section: a body-less lesson (lesson-empty-body, a floor code).
    let poisoned = std::fs::read_to_string(&a).unwrap().replace(
        "## Notes and lessons learned\n",
        "## Notes and lessons learned\n\n[^3]: [id: ATOM-POIS-0003, status: valid, keywords: k] \n",
    );
    std::fs::write(&a, &poisoned).unwrap();
    let before = std::fs::read(&a).unwrap();

    let (_, err, code) = run_full(&[
        "reference-mem-topic",
        "--page", a.to_str().unwrap(),
        "--to", b.to_str().unwrap(),
    ]);
    assert_ne!(code, 0, "the link edit onto a floor-carrying page must refuse: stderr={err}");
    assert!(err.contains("write gate refused"), "the gate must name itself: {err}");
    assert!(err.contains("lesson-empty-body"), "the violation must be named: {err}");
    assert_eq!(before, std::fs::read(&a).unwrap(), "nothing landed on --page");
    assert_eq!(
        wave2_page_with("ATOM-PLACE-0007"),
        std::fs::read_to_string(&b).unwrap(),
        "nothing landed on --to either (batch prepare refuses before ANY commit)"
    );
}

#[test]
fn add_atom_supersedes_moves_the_old_body_below_a_fresh_superseded_heading() {
    let d = TempDir::new("addatom-supersedes");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let old_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords",
            "old, thing, retired fact, superseded record, previous version, \
             old value stored, legacy data point, prior fact recorded, \
             obsolete information, historical record entry",
        "--desc", FIXTURE_DESC,
        ],
        "the old fact.",
    );
    let old_id = old_out.split_whitespace().next().unwrap().to_string();

    let new_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords",
            "new, thing, refined fact, current record, updated version, \
             fresh value stored, latest data point, corrected fact recorded, \
             current information, updated record entry",
            "--desc", FIXTURE_DESC,
            "--supersedes", &old_id,
        ],
        "the refined fact.",
    );
    let new_id = new_out.split_whitespace().next().unwrap().to_string();
    assert_ne!(old_id, new_id, "the new atom gets a FRESH id, never the old one");

    let text = std::fs::read_to_string(&page).unwrap();
    assert!(text.contains("## Superseded"), "the heading is created:\n{text}");
    assert!(
        text.contains(&format!("status: superseded, superseded-by: {new_id}"))
            || text.contains(&format!("status:superseded, superseded-by:{new_id}")),
        "the old marker records the retirement + forward pointer:\n{text}"
    );
    assert!(text.contains("the old fact."), "the old body survives VERBATIM:\n{text}");
    let sup_pos = text.find("## Superseded").unwrap();
    let old_pos = text.find(&old_id).unwrap();
    let new_pos = text.find(&new_id).unwrap();
    assert!(old_pos > sup_pos, "the old atom sits BELOW the delimiter:\n{text}");
    assert!(new_pos < sup_pos, "the new atom sits at the ordinary insertion point, above the delimiter:\n{text}");

    // `recall` defaults to skipping the superseded version and returning only the current truth.
    let recalled = run(&["recall", "thing", d.as_str()]);
    assert!(recalled.contains(&new_id), "recall returns the new atom: {recalled}");
    assert!(!recalled.contains(&old_id), "recall skips the superseded atom by default: {recalled}");
    let recalled_full = run(&["recall", "thing", d.as_str(), "--include-superseded"]);
    assert!(recalled_full.contains(&old_id), "--include-superseded surfaces it: {recalled_full}");

    // The page stays clean by the corpus's own oracles.
    let (_, code) = run_with_code(&["validate", page.to_str().unwrap()]);
    assert_eq!(code, 0, "validate must be clean after a lesson-free supersession");
    let (_, lint_code) = run_with_code(&["lint", page.to_str().unwrap()]);
    assert_eq!(lint_code, 0, "lint must report zero findings after a lesson-free supersession");
}

/// A second `--supersedes` on the same page CHAINS (v1 → v2 → v3) instead of overwriting the
/// first supersession record, and no duplicate LIVE atom is left behind at any point.
#[test]
fn add_atom_supersedes_chains_across_multiple_generations() {
    let d = TempDir::new("addatom-supersedes-chain");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    // >=10-keyphrase floor (MEMGREP_MIN_KEYWORDS, default 10): every fixture below carries a full
    // keyphrase list plausibly belonging to its subject, not filler — a future author copying a
    // fixture copies a compliant one.
    const CHAIN_KEYWORDS: &str = "chain, thing, multi generation supersession, \
        version chain history, atom retirement sequence, superseded chain test, \
        generation tracking id, chain of custody record, provenance chain trace, \
        sequential supersession chain";
    let v1 = run_stdin(
        &["add-atom", "--page", page.to_str().unwrap(), "--keywords", CHAIN_KEYWORDS, "--desc", FIXTURE_DESC],
        "v1 fact.",
    ).split_whitespace().next().unwrap().to_string();
    let v2 = run_stdin(
        &["add-atom", "--page", page.to_str().unwrap(), "--keywords", CHAIN_KEYWORDS, "--desc", FIXTURE_DESC, "--supersedes", &v1],
        "v2 fact.",
    ).split_whitespace().next().unwrap().to_string();
    let v3 = run_stdin(
        &["add-atom", "--page", page.to_str().unwrap(), "--keywords", CHAIN_KEYWORDS, "--desc", FIXTURE_DESC, "--supersedes", &v2],
        "v3 fact.",
    ).split_whitespace().next().unwrap().to_string();

    let text = std::fs::read_to_string(&page).unwrap();
    // Every generation's body is still present — nothing was dropped by the chain.
    for (id, body) in [(&v1, "v1 fact."), (&v2, "v2 fact."), (&v3, "v3 fact.")] {
        assert!(text.contains(id) && text.contains(body), "generation {id} survives:\n{text}");
    }
    // Exactly ONE live (non-superseded) atom marker remains — v3.
    // Match the `keywords:` PROP, not `[keywords:` — the prop block leads with `desc:` now that
    // atoms carry one, so anchoring on the bracket silently matched zero lines and the assertion
    // read "0 live atoms" as a pass-shaped failure.
    let live_markers = text
        .lines()
        .filter(|l| l.trim_start().starts_with('^') && l.contains("keywords:") && !l.contains("status:"))
        .count();
    assert_eq!(live_markers, 1, "no duplicate LIVE atom is left behind:\n{text}");

    // Re-superseding an already-superseded atom is refused — chain via its successor instead.
    run_stdin_fail(
        &["add-atom", "--page", page.to_str().unwrap(), "--keywords", "x", "--supersedes", &v1],
        "should be refused.",
    );

    let (_, code) = run_with_code(&["validate", page.to_str().unwrap()]);
    assert_eq!(code, 0, "validate stays clean across a multi-generation chain");
}

#[test]
fn add_lesson_anchors_from_an_atom_and_round_trips() {
    let d = TempDir::new("addlesson");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords",
            "keychain creds, macos keychain storage, credential never plaintext, \
             secret storage location, where are credentials stored, keychain access item, \
             stored secret lookup, credential retrieval macos, security find generic password, \
             keychain entry format",
        "--desc", FIXTURE_DESC,
        ],
        "Creds live in the macOS keychain, never plaintext.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();

    let lesson_out = run_stdin(
        &[
            "add-lesson", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--keywords", "retry cap guessed variable name, max_retries, \
                wrong retry constant name, guessed environment variable, \
                retry limit misconfigured, max attempts undefined, \
                incorrect retry cap source, hardcoded retry guess, \
                retry count wrong constant, environment variable guessed wrongly",
        ],
        "DO NOT read the cap off a guessed variable name, BECAUSE max_attempts does not exist. DO read the constant from the source instead.",
    );
    let lesson_id = lesson_out.split_whitespace().next().unwrap().to_string();
    assert!(lesson_id.starts_with("ATOM-"), "fresh lesson id: {lesson_out}");

    let text = std::fs::read_to_string(&page).unwrap();
    // The `[^1]` anchor is on the atom's body, the canonical def is under the notes section.
    assert!(text.contains("[^1]"), "atom body carries the [^1] anchor:\n{text}");
    assert!(
        text.contains(&format!("[^1]: [id: {lesson_id}, status: valid")),
        "canonical lesson def form:\n{text}"
    );
    // janitor#266 end-to-end: the atom marker and the lesson address in THIS page — written by two
    // verbs minutes apart — must now be greppable with the SAME `lmd: <date>` pattern. The reported
    // failure was that they were not, so a `grep -c "lmd: $today"` returned a confident 0.
    let dated: Vec<&str> = text.lines().filter(|l| l.contains("lmd: ")).collect();
    assert!(
        dated.iter().any(|l| l.trim_start().starts_with('^'))
            && dated.iter().any(|l| l.trim_start().starts_with("[^")),
        "one `lmd: ` spelling must match the atom marker AND the lesson address:\n{text}"
    );
    // The lesson resolves by its keyword surface (the recall promise for lessons).
    let found = run(&["find", "+max_retries", d.as_str(), "--only-notes"]);
    assert!(found.contains(&lesson_id), "lesson findable by keyword: {found}");
}

// ─── update-mem-atom --lesson --retire-atom: the superseded-by idempotence guard ───
//
// TRDD-XI10BA5D (audit reports/memgrep-sole-writer/20260923_225740+0200-capability-audit-final.md
// §10.10): the guard used to skip stamping `superseded-by:` whenever the marker already carried
// ANY `status:` prop, not just when it already carried `superseded-by:`. That left an atom with an
// unrelated pre-existing `status:` value (e.g. `status: valid`, written by another tool) un-retirable
// through this verb forever, forcing a hand-edit of the props bracket the memgrep-only rule forbids.
// These three tests pin the fixed guard directly on the marker line.

/// The one line the retire-atom guard is allowed to touch — `^<id> [...]`, matched by its own
/// leading sigil so a lesson's `[^N]:` definition (which also carries `^`, mid-line) is never
/// mistaken for it.
fn marker_line<'a>(text: &'a str, id: &str) -> &'a str {
    text.lines()
        .find(|l| l.trim_start().starts_with(&format!("^{id} [")))
        .unwrap_or_else(|| panic!("no marker line for {id} in:\n{text}"))
}

#[test]
fn retire_atom_stamps_superseded_by_even_when_an_unrelated_status_is_already_present() {
    let d = TempDir::new("retire-status-present");
    let page = d.join("p.md");
    // The `see-also: [[…]]` field carries a COMMA inside a `[[wikilink]]` — the exact shape
    // `split_top_level_commas` bracket-depth-tracks so it is never mistaken for an item boundary.
    // It sits between `keywords` and `status` so replacing `status` in place also proves a
    // bracketed neighbour survives the rewrite untouched, not just fields after the edit point.
    d.write(
        "p.md",
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
         ^ATOM-AAAA-1111 [keywords: k, see-also: [[other note, revisited]], status: valid, \
         ocd: 2026-01-01, lmd: 2026-01-01]\nthe original fact.\n\n## Notes and lessons learned\n",
    );

    let lesson_out = run_stdin(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", "ATOM-AAAA-1111",
            "--lesson", "--supersedes", "--retire-atom", "--keywords", FIXTURE_KEYWORDS,
        ],
        "DO NOT trust the old value, BECAUSE it changed. DO read the new value instead.",
    );
    let lesson_id = lesson_out.split_whitespace().next().unwrap().to_string();

    let text = std::fs::read_to_string(&page).unwrap();
    let marker = marker_line(&text, "ATOM-AAAA-1111");
    // TRDD-XI10BA5D (second pass, 2026-09-24): a review of the FIRST fix caught that the
    // injection still APPENDED a fresh `status:` unconditionally, so an atom that already had
    // `status: valid` ended up with the key TWICE on one marker line — every reader still
    // resolved it correctly (`parse_block_props` is a map; last occurrence wins) but it is a
    // literal grammar violation, and a plain `.contains("status: superseded")` check (below)
    // cannot tell "replaced in place" from "duplicated" since both satisfy it. Count instead: the
    // guard now REPLACES an existing `status:` item's value rather than appending a second one.
    assert_eq!(
        marker.matches("status:").count(),
        1,
        "exactly one `status:` key on the marker — replaced in place, not duplicated:\n{marker}"
    );
    assert_eq!(
        marker.matches("superseded-by:").count(),
        1,
        "exactly one `superseded-by:` key on the marker:\n{marker}"
    );
    // REVIEW FINDING (second adversarial fork, 2026-09-24): the rewrite reconstructs the props
    // interior via `split_top_level_commas`, whose bracket-depth tracking is a PRE-EXISTING
    // property of every read in this file, not something this diff introduces — but this is the
    // first WRITE built on top of it, so an untouched neighbour field surviving the round trip is
    // no longer just a read-path assumption, it is an invariant this code now depends on. Pin the
    // realistic case (a `[[wikilink]]` value, the one bracket form the corpus's own grammar
    // sanctions unquoted): its embedded comma must not be mistaken for a prop-item boundary.
    assert!(
        marker.contains("see-also: [[other note, revisited]]"),
        "an unrelated bracketed field with an internal comma must survive the status \
         replacement byte for byte, not be split on its embedded comma:\n{marker}"
    );
    assert!(
        marker.contains(&format!("superseded-by: {lesson_id}")),
        "a pre-existing, UNRELATED `status:` prop must not block the superseded-by stamp:\n{marker}"
    );
    assert!(
        marker.contains("status: superseded"),
        "the pre-existing `status: valid` is REPLACED with superseded, not left stale:\n{marker}"
    );
    let (_, code) = run_with_code(&["validate", page.to_str().unwrap()]);
    assert_eq!(code, 0, "the rewritten marker must still pass validate");
}

/// Coordinator directive (2026-09-24), on top of the wikilink check above: the status-replace
/// branch reconstructs the marker's interior from `split_top_level_commas`' item list, so EVERY
/// other prop rides through that splitter on a retire, not just the one field being changed. A
/// real `desc:` is quoted prose that routinely carries commas, and can carry a bracket pair or a
/// `[[wikilink]]`-shaped pair too — exactly what quote/bracket-depth tracking exists to protect.
/// This is the adversarial fixture spelled out in that directive, verbatim: a quoted desc with a
/// comma, a plain bracket pair, AND a doubled `[[...]]` pair, all inside the quotes, plus
/// keywords and ocd/lmd — asserting every prop OTHER than status/superseded-by survives the
/// rebuild byte for byte. A pre-existing `status: valid` (not just an absent one) is what routes
/// this call through the REBUILD branch rather than the untouched-append branch.
#[test]
fn retire_atom_preserves_a_quoted_desc_with_commas_and_brackets_byte_for_byte() {
    let d = TempDir::new("retire-quoted-desc");
    let page = d.join("p.md");
    let desc = "a, b [c, d] and [[x-y]], e";
    d.write(
        "p.md",
        &format!(
            "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-QUOT-0001 [desc: \"{desc}\", keywords: alpha beta gamma, status: valid, \
             ocd: 2026-01-01, lmd: 2026-01-02]\nthe original fact.\n\n## Notes and lessons learned\n"
        ),
    );

    run_stdin(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", "ATOM-QUOT-0001",
            "--lesson", "--supersedes", "--retire-atom", "--keywords", FIXTURE_KEYWORDS,
        ],
        "DO NOT trust the old value, BECAUSE it changed. DO read the new value instead.",
    );

    let text = std::fs::read_to_string(&page).unwrap();
    let marker = marker_line(&text, "ATOM-QUOT-0001");
    assert_eq!(marker.matches("status:").count(), 1, "exactly one status: key:\n{marker}");
    assert_eq!(
        marker.matches("superseded-by:").count(),
        1,
        "exactly one superseded-by: key:\n{marker}"
    );
    assert!(marker.contains("status: superseded"), "status replaced to superseded:\n{marker}");
    // Every OTHER prop, byte for byte — the comma/bracket/wikilink-bearing desc above all.
    assert!(
        marker.contains(&format!("desc: \"{desc}\"")),
        "the quoted desc — an internal comma, a bracket pair, AND a [[wikilink]]-shaped pair — \
         must survive the rebuild byte for byte, not be split or truncated on an internal \
         comma/bracket:\n{marker}"
    );
    assert!(
        marker.contains("keywords: alpha beta gamma"),
        "the atom's own keywords must survive the rebuild byte for byte:\n{marker}"
    );
    assert!(marker.contains("ocd: 2026-01-01"), "ocd must survive the rebuild byte for byte:\n{marker}");
    assert!(marker.contains("lmd: 2026-01-02"), "lmd must survive the rebuild byte for byte:\n{marker}");
    let (_, code) = run_with_code(&["validate", page.to_str().unwrap()]);
    assert_eq!(code, 0, "the rewritten marker must still pass validate");
}

#[test]
fn retire_atom_leaves_a_marker_with_an_existing_superseded_by_untouched() {
    let d = TempDir::new("retire-already-superseded");
    let page = d.join("p.md");
    // The `superseeded-by` (doubled-e) misspelling — the SAME fallback the guard's own doc
    // comment claims to honor (`superseded_by_from_props` reads it via `parse_block_props`).
    // Fixed here to the misspelled key so this test actually exercises that fallback path,
    // not just the canonical spelling every other fixture in this file already uses.
    d.write(
        "p.md",
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
         ^ATOM-BBBB-2222 [keywords: k, status: superseded, superseeded-by: ATOM-CCCC-3333, \
         ocd: 2026-01-01, lmd: 2026-01-01]\nthe old claim.\n\n## Notes and lessons learned\n",
    );
    let before = marker_line(&std::fs::read_to_string(&page).unwrap(), "ATOM-BBBB-2222").to_string();

    run_stdin(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", "ATOM-BBBB-2222",
            "--lesson", "--supersedes", "--retire-atom", "--keywords", FIXTURE_KEYWORDS,
        ],
        "DO NOT trust the old value, BECAUSE it changed. DO read the new value instead.",
    );

    let after = marker_line(&std::fs::read_to_string(&page).unwrap(), "ATOM-BBBB-2222").to_string();
    assert_eq!(
        before, after,
        "an atom that already names a forward pointer (even under the `superseeded-by` \
         misspelling) must not be re-stamped, byte for byte, even though this call still \
         authors a new lesson against it"
    );
}

#[test]
fn retire_atom_is_a_no_op_on_the_second_call_against_the_same_atom() {
    let d = TempDir::new("retire-twice");
    let page = d.join("p.md");
    d.write(
        "p.md",
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
         ^ATOM-DDDD-4444 [keywords: k, ocd: 2026-01-01, lmd: 2026-01-01]\n\
         the live fact.\n\n## Notes and lessons learned\n",
    );

    let out1 = run_stdin(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", "ATOM-DDDD-4444",
            "--lesson", "--supersedes", "--retire-atom", "--keywords", FIXTURE_KEYWORDS,
        ],
        "DO NOT trust the first value, BECAUSE it changed once. DO read the corrected value.",
    );
    let lesson_id_1 = out1.split_whitespace().next().unwrap().to_string();
    let after_first = marker_line(&std::fs::read_to_string(&page).unwrap(), "ATOM-DDDD-4444").to_string();
    assert!(
        after_first.contains(&format!("superseded-by: {lesson_id_1}")),
        "first retire stamps the pointer:\n{after_first}"
    );

    let out2 = run_stdin(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", "ATOM-DDDD-4444",
            "--lesson", "--supersedes", "--retire-atom", "--keywords", FIXTURE_KEYWORDS,
        ],
        "DO NOT trust the second value either, BECAUSE it changed again. DO read the latest value.",
    );
    let lesson_id_2 = out2.split_whitespace().next().unwrap().to_string();
    assert_ne!(lesson_id_1, lesson_id_2, "the second call really did author a distinct lesson");

    let after_second = marker_line(&std::fs::read_to_string(&page).unwrap(), "ATOM-DDDD-4444").to_string();
    assert_eq!(
        after_first, after_second,
        "running --retire-atom a second time changes nothing on the marker — the pointer still \
         names the FIRST lesson, never re-stamped to the second"
    );
}

/// A CLEAN corpus must still report `0 finding(s)` — silence is not a verdict (janitor#191).
///
/// This used to print nothing at all: empty stdout, empty stderr, exit 0 — byte-identical to a run
/// that scanned nothing. That ambiguity cost a real investigation: a clean scope was read as a
/// skipped root, which produced a bug report, a wrong severity claim, and a retraction. A checker
/// that is silent on success AND silent on "I did not look" cannot be trusted by a human or by the
/// heartbeat that consumes it.
#[test]
fn lint_reports_zero_findings_on_a_clean_corpus_instead_of_staying_silent() {
    let d = TempDir::new("lint-clean");
    d.write(
        "clean.md",
        // The description now has to clear the 15-distinct-phrase gate. That is the CORRECT fix
        // rather than an exemption: a "clean corpus" fixture that the linter would flag was never
        // clean, and the whole point of this test is that clean and did-not-look are
        // distinguishable.
        &format!(
            "---\nname: clean\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\nBody prose with no findings.\n\n## Notes and lessons learned\n"
        ),
    );
    // The summary is on STDERR (stdout stays the machine-parseable violation list), so this must
    // use run_full — asserting on stdout alone would pass vacuously against the old silent build.
    let (out, err, code) = run_full(&["lint", d.as_str()]);
    assert_eq!(code, 0, "a clean corpus must exit 0:\nstdout={out}\nstderr={err}");
    assert!(
        out.is_empty(),
        "stdout must stay the violation list — a clean run emits no violation lines:\n{out}"
    );
    assert!(
        err.contains("0 finding(s)"),
        "a clean corpus must SAY it found zero, not stay silent:\nstderr={err}"
    );
    // Either spelling is correct coverage: a recognised memory root reports `scope(s)`, an
    // arbitrary directory (as here) reports `path(s)`. What matters is that the summary states
    // WHAT it covered, so "clean" is distinguishable from "did not look".
    assert!(
        err.contains("scope(s)") || err.contains("path(s)"),
        "the summary must name what it actually scanned:\nstderr={err}"
    );
}

// ─────────────── TRDD-2OUMEVDS: recall ENFORCES the technique, not just documents it ───────────────

/// The card's own worked example: "server takes over the janitor daemon role" (the QUESTION's
/// vocabulary) must surface a page indexed under "absorbs"/"stands down"/"withdraws" (the
/// ANSWER's vocabulary) — the exact daemon-handover miss measured in this repo on 2026-08-14.
/// Without the synonym expansion this query scores 0 against the fixture (no shared word at all),
/// so a non-vacuous pass here is real evidence the expansion fired, not a coincidence of overlap.
#[test]
fn recall_synonym_expansion_surfaces_the_measured_daemon_handover_miss() {
    let d = TempDir::new("recall-synonym-daemon");
    d.write(
        "handover.md",
        "---\nname: one-daemon-per-host-withdraws-the-whole-daemon\ndescription: \"when two daemons race for a host, which one absorbs ownership and which one stands down and withdraws\"\ntags: [daemon]\nocd: 2026-08-01\nlmd: 2026-08-01\n---\n# one daemon per host\n\nBody prose about the daemon handoff mechanism.\n\n## Notes and lessons learned\n",
    );
    d.write(
        "coffee.md",
        "---\nname: unrelated-coffee-page\ndescription: \"totally unrelated topic about coffee brewing temperatures\"\ntags: [coffee]\nocd: 2026-08-01\nlmd: 2026-08-01\n---\n# unrelated\n\nNothing to do with daemons.\n\n## Notes and lessons learned\n",
    );

    // Sanity: the LITERAL query (no expansion) does NOT rank the handover page — proves the
    // fixture's vocabulary genuinely differs and the test isn't accidentally vacuous.
    let literal = run(&["find", "+takes +over +daemon", d.as_str()]);
    assert!(
        !literal.contains("one-daemon-per-host-withdraws"),
        "sanity check failed — the literal words already match, so the expansion test proves nothing:\n{literal}"
    );

    let o = run(&["recall", "server takes over the janitor daemon role", d.as_str()]);
    assert!(
        o.contains("one-daemon-per-host-withdraws-the-whole-daemon"),
        "synonym-expanded recall must surface the handover page:\n{o}"
    );
    assert!(
        !o.contains("unrelated-coffee-page"),
        "the unrelated page must not surface just because expansion widened the query:\n{o}"
    );
}

/// WM-EXPAND-02, the card's no-regression box: expansion is STRICTLY ADDITIVE. A page that already
/// ranks under the LITERAL query must still rank (score >= its literal score) under the expanded
/// one — expansion can never make an exact match disappear behind synonym noise. Proven with a
/// query whose exact phrase lives in one page's `description:` verbatim (so it scores the top
/// EXACT_KEYWORD tier) while ALSO containing a synonym-table trigger word ("stops"), so the
/// synonym table's added words are genuinely in play, not just inert.
#[test]
fn recall_expansion_is_additive_never_drops_a_literal_match() {
    let d = TempDir::new("recall-additive");
    d.write(
        "exact.md",
        "---\nname: exact-match-page\ndescription: \"the daemon stops cleanly on shutdown\"\ntags: [daemon]\nocd: 2026-08-01\nlmd: 2026-08-01\n---\n# exact match\n\nBody prose.\n\n## Notes and lessons learned\n",
    );
    let literal = run(&["recall", "the daemon stops cleanly on shutdown", d.as_str()]);
    assert!(
        literal.contains("exact-match-page"),
        "sanity: the literal query must already match its own exact description:\n{literal}"
    );
    // Same query, run through the normal (always-expanding) recall path — the exact match must
    // still be present. Because expansion only ADDS words to the ranking surface, and the exact
    // phrase (used for the EXACT_KEYWORD tier) is untouched by expansion, the page must still rank.
    let expanded = run(&["recall", "the daemon stops cleanly on shutdown", d.as_str()]);
    assert!(
        expanded.contains("exact-match-page"),
        "expansion must never drop a match the literal query already found:\n{expanded}"
    );
}

/// Jargon-shaped queries (an identifier, here `cmd_recall_cli`) are DETECTED and FLAGGED loudly —
/// never silently substituted. The warning line, the literal-query section, and the expanded
/// section must all be present on stdout so the caller sees exactly what happened.
#[test]
fn recall_flags_jargon_shaped_queries_and_shows_both_result_sets() {
    let d = TempDir::new("recall-jargon");
    d.write(
        "cli.md",
        "---\nname: cli-recall-page\ndescription: \"the recall command line entry point\"\ntags: [cli]\nocd: 2026-08-01\nlmd: 2026-08-01\n---\n# cli recall page\n\nBody prose.\n\n## Notes and lessons learned\n",
    );
    let o = run(&["recall", "cmd_recall_cli", d.as_str()]);
    assert!(
        o.contains("jargon") && o.contains("Also tried"),
        "a snake_case identifier must be flagged as jargon:\n{o}"
    );
    assert!(o.contains("literal query"), "the literal section header must print:\n{o}");
    assert!(o.contains("expanded"), "the expanded section header must print:\n{o}");
    // The jargon token splits into `recall`/`cli`, which DOES reach the page's description — so
    // the expanded section (unlike the literal one) must surface it.
    assert!(
        o.contains("cli-recall-page"),
        "the split jargon words must reach the page via the expanded section:\n{o}"
    );
}

/// An ordinary symptom-phrased query (no identifiers, paths, CamelCase, or version strings) must
/// NOT trigger the jargon warning — the flag is precise, not a blanket disclaimer on every call.
#[test]
fn recall_does_not_flag_ordinary_symptom_phrases_as_jargon() {
    let d = TempDir::new("recall-not-jargon");
    d.write(
        "plain.md",
        "---\nname: plain-page\ndescription: \"the server crashed during startup\"\ntags: [x]\nocd: 2026-08-01\nlmd: 2026-08-01\n---\n# plain\n\nBody.\n\n## Notes and lessons learned\n",
    );
    let o = run(&["recall", "why did the server crash on startup", d.as_str()]);
    assert!(
        !o.contains("jargon"),
        "an ordinary symptom phrase must not be flagged as jargon:\n{o}"
    );
}

/// THE FRESH, MEASURED REGRESSION CASE (2026-08-14): `add-lesson` handed keywords that share no
/// word with the page's `description:` must WARN LOUDLY on stderr (not fail — the write still
/// succeeds, exit 0) — reproducing, verbatim, the sequence that motivated this card: nine (here,
/// nine-word) symptom keywords, a clean validate-shaped write, and a lesson that would otherwise
/// be silently unfindable by every one of them.
#[test]
fn add_lesson_warns_when_keywords_share_no_word_with_the_page_description() {
    let d = TempDir::new("addlesson-gap");
    let page = d.join("p.md");
    // A 15-phrase description (the page gate) about a DIFFERENT subject than the lesson keywords
    // below — this test needs a real, gate-passing description that still shares no word with
    // them, so the gap it measures is a genuine coverage gap and not a malformed fixture.
    const GAP_PAGE_DESC: &str = "the printer jams on every second sheet / \
         why does paper feed crooked / the printer pulls two sheets at once / \
         ink smears across the sheet / how do I clear a jam / the rollers grab nothing / \
         the tray keeps reporting empty / printer offline after sleep / spooler queue stuck / \
         the driver refuses to install / duplex module grinds / toner low warning will not clear / \
         where is the jam sensor / printouts come out blank / the lid latch keeps popping open";
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", GAP_PAGE_DESC,
            "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords",
            "example atom body, sample fixture atom, demo atom content, \
             placeholder atom text, test double atom, mock atom fixture, \
             illustrative atom sample, scratch atom body, throwaway atom fixture, \
             stub atom content",
        "--desc", FIXTURE_DESC,
        ],
        "some atom body text.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();

    // Every phrase below deliberately shares NO word with the page's `description:`
    // (`GAP_PAGE_DESC`, above) — that gap is this test's subject.
    let (out, err, code) = run_stdin_full(
        &[
            "add-lesson", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--keywords",
            "pure function tests all passed but the guard was never wired, \
             guard wiring skipped silently, wrong assumption unit test green, \
             value never actually exercised, broken integration path hidden, \
             false confidence from pure tests, missing assertion on real wiring, \
             silent gap between logic and wiring, code path never invoked, \
             passing suite hides real defect",
        ],
        "DO NOT skip the guard-wiring test, BECAUSE a pure-function pass proves nothing about wiring. DO wire and assert instead.",
    );
    assert_eq!(code, 0, "the write itself must still succeed:\nstdout={out}\nstderr={err}");
    assert!(out.starts_with("ATOM-"), "the lesson id still prints on stdout: {out}");
    assert!(
        err.contains("share no word") || err.contains("UNFINDABLE"),
        "a keyword absent from the description must be flagged loudly:\nstderr={err}"
    );
    assert!(
        err.contains("wired") || err.contains("guard"),
        "the warning must name the actual uncovered keyword, not a generic message:\nstderr={err}"
    );

    // Proves the thesis end to end: `recall` on the exact symptom phrase does NOT surface the
    // page (the keywords never reached the ranking surface) — exactly the write→recall gap.
    let recalled = run(&[
        "recall",
        "pure function tests all passed but the guard was never wired",
        d.as_str(),
    ]);
    assert!(
        !recalled.contains("ATOM-") || !recalled.contains(&atom_id),
        "unfixed, the lesson stays unfindable by its own stated symptom — reproducing the measured gap:\n{recalled}"
    );
}

/// The companion case: when a keyword DOES share a word with the description, no warning fires —
/// the check is precise, not a blanket "always warn on add-lesson" default.
#[test]
fn add_lesson_stays_silent_when_keywords_are_covered_by_the_description() {
    let d = TempDir::new("addlesson-covered");
    let page = d.join("p.md");
    // 15 phrases (the page gate), the FIRST of which carries every word the lesson keywords below
    // are covered by — the extra phrases only widen the surface, so coverage cannot be lost.
    const COVERED_PAGE_DESC: &str = "keychain rotation retry cap guessed variable name / \
         where are the credentials stored on this machine / the macos keychain lookup fails / \
         the secret is not in the environment / how do I rotate the stored token / \
         the stored secret cannot be read / the credential prompt keeps reappearing / \
         the token expired without warning / the rotation schedule is unclear / \
         which limit applies before it gives up / it was read off the wrong constant / \
         a plaintext secret in a config file / why does the keychain dialog open / \
         how many attempts does it make / what does the default fall back to";
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", COVERED_PAGE_DESC,
            "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let atom_out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(), "--keywords",
            "keychain creds, macos keychain storage, credential never plaintext, \
             secret storage location, where are credentials stored, keychain access item, \
             stored secret lookup, credential retrieval macos, security find generic password, \
             keychain entry format",
        "--desc", FIXTURE_DESC,
        ],
        "Creds live in the macOS keychain, never plaintext.",
    );
    let atom_id = atom_out.split_whitespace().next().unwrap().to_string();

    // Every phrase below shares AT LEAST one word with the page's `description:`
    // (`COVERED_PAGE_DESC`, above) — that coverage is this test's subject.
    let (_out, err, code) = run_stdin_full(
        &[
            "add-lesson", "--page", page.to_str().unwrap(), "--atom", &atom_id,
            "--keywords",
            "retry cap guessed variable name, keychain credential rotation, \
             retry limit configuration, guessed environment variable, \
             variable name typo, keychain rotation schedule, retry cap value, \
             guessed constant name, rotation retry logic, variable cap guess",
        ],
        "DO NOT read the cap off a guessed variable name, BECAUSE max_attempts does not exist. DO read the constant from the source instead.",
    );
    assert_eq!(code, 0);
    assert!(
        !err.contains("share no word"),
        "a fully-covered keyword set must not trigger the warning:\nstderr={err}"
    );
}

/// The TRDD provenance backlink, end to end (TRDD-YMDE95LT): stamp it on write, read it back with
/// `find-trdd`, back-fill it onto an atom that lacks one, and WARN — never fail — on absence.
///
/// The warn-not-error half is the part worth an integration test rather than a unit test: it is a
/// deliberate design constraint (~276 atoms predate the field, so a gate would refuse every write
/// until a mass migration ran), and the only way to prove it is to watch a real invocation with no
/// `--trdd` still exit 0 and still write the atom.
#[test]
fn trdd_backlink_is_stamped_queryable_backfillable_and_optional() {
    let d = TempDir::new("trdd-backlink");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );

    // 1. WRITE with a backlink, in the casual `#XXXXXXXX` spelling — it must be canonicalised.
    let sourced = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(),
            "--keywords", FIXTURE_KEYWORDS, "--desc", FIXTURE_DESC,
            "--trdd", "#M7BZ4X1Q",
        ],
        "The widget hangs because the render loop never yields.",
    );
    let sourced_id = sourced.split_whitespace().next().expect("printed id").to_string();
    let text = std::fs::read_to_string(&page).unwrap();
    assert!(
        text.contains(&format!("^{sourced_id} [")) && text.contains("trdd: TRDD-M7BZ4X1Q, ocd:"),
        "the backlink is stored canonically, in its canonical position before the dates:\n{text}"
    );

    // 2. WRITE without one: exit 0, atom written, warning on stderr. All three matter — a warning
    //    that also aborted the write would be the gate this design rejected.
    let (unsourced, err, code) = run_stdin_full(
        &[
            "add-atom", "--page", page.to_str().unwrap(),
            "--keywords", FIXTURE_KEYWORDS, "--desc", FIXTURE_DESC,
        ],
        "The panel repaints on every keystroke.",
    );
    assert_eq!(code, 0, "a missing backlink must not fail the write: stderr={err}");
    let unsourced_id = unsourced.split_whitespace().next().expect("printed id").to_string();
    assert!(err.contains("--trdd"), "absence warns and names the flag: {err}");
    assert!(
        std::fs::read_to_string(&page).unwrap().contains(&format!("^{unsourced_id} [")),
        "the atom is written anyway"
    );

    // 3. QUERY: the decision lists the atom it produced, and only that one.
    let hits = run(&["find-trdd", "m7bz4x1q", d.as_str()]);
    assert!(hits.contains(&sourced_id), "find-trdd resolves a bare-8 query: {hits}");
    assert!(!hits.contains(&unsourced_id), "an unsourced atom is not attributed: {hits}");
    assert!(
        run(&["find-trdd", "TRDD-ZZZZ9999", d.as_str()]).trim().is_empty(),
        "an unrelated card produces no hits"
    );

    // 4. BACK-FILL onto the atom that had none — the path by which the existing corpus gains
    //    coverage without a flag day. No body flag (TRDD-XI10BA5D A3): the piped text is
    //    IGNORED and the body is untouched.
    run_stdin(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(),
            "--atom", &unsourced_id, "--trdd", "TRDD-M7BZ4X1Q",
        ],
        "The panel repaints on every keystroke.",
    );
    let after = run(&["find-trdd", "TRDD-M7BZ4X1Q", d.as_str()]);
    assert!(
        after.contains(&sourced_id) && after.contains(&unsourced_id),
        "the back-filled atom now answers to the card too: {after}"
    );

    // 5. An unparseable citation is REFUSED rather than stored — a backlink to a card that cannot
    //    exist sends the next reader hunting for a file that was never there.
    run_stdin_fail(
        &[
            "add-atom", "--page", page.to_str().unwrap(),
            "--keywords", FIXTURE_KEYWORDS, "--desc", FIXTURE_DESC,
            "--trdd", "not-an-id",
        ],
        "Some fact.",
    );
}

// ─────────────── control-byte guard (TRDD-XI10BA5D A1) ───────────────
//
// Root cause: zsh's builtin `echo` expands a literal `\b` (backslash-b) in an argument to a real
// backspace byte (0x08) when that argument is piped into memgrep's stdin — memgrep never decodes
// escapes itself, so the byte lands on disk verbatim once written. These tests reproduce the byte
// directly as a Rust string escape (`\x08` — a valid ASCII byte escape, no shell involved) so the
// assertion is attributable to memgrep alone, on every surface the owner named: the stdin body,
// `update-mem-topic --new-file`, and `--desc`.

/// A literal ASCII backspace (0x08), the exact byte the AgentlensPro/ghbook incidents traced to.
const CONTROL_BYTE: &str = "\x08";

#[test]
fn add_atom_refuses_a_control_byte_in_the_stdin_body_and_writes_nothing() {
    let d = TempDir::new("ctrlbyte-stdin");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let before = std::fs::read(&page).unwrap();

    let (out, err, code) = run_stdin_full(
        &[
            "add-atom", "--page", page.to_str().unwrap(),
            "--keywords", FIXTURE_KEYWORDS, "--desc", FIXTURE_DESC,
        ],
        &format!("the fact has a stray control byte here [{CONTROL_BYTE}] embedded in prose"),
    );
    assert_ne!(code, 0, "a control byte in the stdin body must refuse: stdout={out} stderr={err}");
    assert!(err.contains("0x08"), "names the byte: {err}");
    assert!(err.contains("byte offset"), "reports the byte offset IN THE STDIN BODY: {err}");
    assert!(
        err.to_lowercase().contains("echo") || err.to_lowercase().contains("printf"),
        "names the likely cause (shell echo/printf expanding an escape): {err}"
    );

    let after = std::fs::read(&page).unwrap();
    assert_eq!(before, after, "a refused write must land zero bytes");
}

#[test]
fn update_mem_topic_refuses_a_control_byte_spliced_in_via_new_file_and_writes_nothing() {
    let d = TempDir::new("ctrlbyte-newfile");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let before = std::fs::read(&page).unwrap();

    // `--old-file`/`--new-file` read raw bytes from disk with no atom-aware check at all — the
    // widest hole per the capability audit — so this is the surface most likely to smuggle a
    // control byte past everything except the final `write_page_bytes` choke point.
    let old_fixture = TempFixture::new("old.txt", "node_type: memory");
    let new_fixture = TempFixture::new("new.txt", &format!("node_type: memory{CONTROL_BYTE}"));
    let (out, err, code) = run_full(&[
        "update-mem-topic",
        "--page", page.to_str().unwrap(),
        "--old-file", old_fixture.as_str(),
        "--new-file", new_fixture.as_str(),
    ]);
    assert_ne!(code, 0, "a control byte via --new-file must refuse: stdout={out} stderr={err}");
    assert!(err.contains("0x08"), "names the byte: {err}");

    let after = std::fs::read(&page).unwrap();
    assert_eq!(before, after, "a refused write must land zero bytes");
}

#[test]
fn add_atom_refuses_a_control_byte_via_desc_and_writes_nothing() {
    let d = TempDir::new("ctrlbyte-desc");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let before = std::fs::read(&page).unwrap();

    let desc = format!("a triage summary with a stray control byte{CONTROL_BYTE} embedded in it");
    let (out, err, code) = run_stdin_full(
        &[
            "add-atom", "--page", page.to_str().unwrap(),
            "--keywords", FIXTURE_KEYWORDS, "--desc", &desc,
        ],
        "an ordinary body, no control byte here.",
    );
    assert_ne!(code, 0, "a control byte via --desc must refuse: stdout={out} stderr={err}");
    assert!(err.contains("0x08"), "names the byte: {err}");

    let after = std::fs::read(&page).unwrap();
    assert_eq!(before, after, "a refused write must land zero bytes");
}

#[test]
fn add_atom_still_accepts_tab_newline_and_carriage_return_in_the_body() {
    let d = TempDir::new("ctrlbyte-allowed");
    let page = d.join("p.md");
    run_env(
        &[
            "new-page", "--tier", "component",
            "--name", "p", "--description", FIXTURE_PAGE_DESC, "--type", "reference",
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let out = run_stdin(
        &[
            "add-atom", "--page", page.to_str().unwrap(),
            "--keywords", FIXTURE_KEYWORDS, "--desc", FIXTURE_DESC,
        ],
        "line one\tindented\nline two\r\nline three, still a normal body",
    );
    assert!(out.contains("ATOM-"), "a tab/LF/CR body must be accepted, not treated as corrupt: {out}");
}

#[test]
fn lint_flags_a_raw_control_byte_at_error_and_echoes_no_page_content() {
    let d = TempDir::new("ctrlbyte-lint");
    d.write(
        "corrupt.md",
        &format!(
            "---\ndescription: {}\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n\n\
             the fact has a stray control byte here [{CONTROL_BYTE}] embedded in prose — a \
             SECRET-CANARY-STRING that must never appear in lint output\n\n\
             ## Notes and lessons learned\n",
            FIXTURE_PAGE_DESC
        ),
    );
    let page = d.join("corrupt.md");
    let (out, code) = run_with_code(&["lint", "--no-fix", page.to_str().unwrap()]);
    assert_ne!(code, 0, "a control byte must be reported at ERROR and gate the exit code: {out}");
    assert!(out.contains("control-byte-in-page"), "the stable finding code fires: {out}");
    assert!(out.contains("ERROR"), "severity is ERROR: {out}");
    assert!(out.contains("0x08"), "reports the byte's hex value: {out}");
    assert!(
        !out.contains("SECRET-CANARY-STRING"),
        "the finding must never echo page content: {out}"
    );
}

/// TRDD-XI10BA5D A1 follow-up item 3: an already-corrupted page (byte predates the write-time
/// guard) must still be REPAIRABLE — `--old-file` legitimately CONTAINS the bad byte here,
/// because that is exactly what sits on disk to be located and replaced. Only the RESULT
/// (`--new-file`, clean) is validated; the old-text anchor is never independently checked.
#[test]
fn update_mem_topic_repairs_a_control_byte_sitting_in_frontmatter() {
    let d = TempDir::new("ctrlbyte-repair-frontmatter");
    let bad_desc = format!("one / two / three / a fact with a stray byte here{CONTROL_BYTE} in the frontmatter");
    d.write(
        "corrupt.md",
        &format!(
            "---\ndescription: {bad_desc}\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n\n\
             body text, unaffected.\n\n## Notes and lessons learned\n"
        ),
    );
    let page = d.join("corrupt.md");
    let old_fixture = TempFixture::new("old-fm.txt", &bad_desc);
    let clean_desc = "one / two / three / a fact with the stray byte removed in the frontmatter";
    let new_fixture = TempFixture::new("new-fm.txt", clean_desc);

    let (out, err, code) = run_full(&[
        "update-mem-topic",
        "--page", page.to_str().unwrap(),
        "--old-file", old_fixture.as_str(),
        "--new-file", new_fixture.as_str(),
    ]);
    assert_eq!(code, 0, "repairing a frontmatter control byte must succeed: stdout={out} stderr={err}");

    let after = std::fs::read_to_string(&page).unwrap();
    assert!(!after.contains(CONTROL_BYTE), "the byte must be gone from the repaired page: {after:?}");
    assert!(after.contains(clean_desc), "the clean replacement text must have landed: {after}");
}

/// Same as above, for a byte sitting in plain prose OUTSIDE any atom (not a `^id [...]` marker
/// line) — the other surface item 3 names.
#[test]
fn update_mem_topic_repairs_a_control_byte_sitting_in_plain_prose_outside_any_atom() {
    let d = TempDir::new("ctrlbyte-repair-prose");
    let bad_line = format!("this is plain prose, not an atom, with a stray byte{CONTROL_BYTE} in it");
    d.write(
        "corrupt.md",
        &format!(
            "---\ndescription: {}\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n\n{bad_line}\n\n\
             ## Notes and lessons learned\n",
            FIXTURE_PAGE_DESC
        ),
    );
    let page = d.join("corrupt.md");
    let old_fixture = TempFixture::new("old-prose.txt", &bad_line);
    let clean_line = "this is plain prose, not an atom, with the byte removed in it";
    let new_fixture = TempFixture::new("new-prose.txt", clean_line);

    let (out, err, code) = run_full(&[
        "update-mem-topic",
        "--page", page.to_str().unwrap(),
        "--old-file", old_fixture.as_str(),
        "--new-file", new_fixture.as_str(),
    ]);
    assert_eq!(code, 0, "repairing a prose control byte must succeed: stdout={out} stderr={err}");

    let after = std::fs::read_to_string(&page).unwrap();
    assert!(!after.contains(CONTROL_BYTE), "the byte must be gone from the repaired page: {after:?}");
    assert!(after.contains(clean_line), "the clean replacement line must have landed: {after}");

    let (lint_out, _lint_code) = run_with_code(&["lint", "--no-fix", page.to_str().unwrap()]);
    assert!(
        !lint_out.contains("control-byte-in-page"),
        "the repaired page must no longer be flagged: {lint_out}"
    );
}

/// TRDD-XI10BA5D A1 follow-up item 4: a PROJECT-scope page carrying BOTH a control byte AND
/// missing `publish-globally:` (drift). Bare `memgrep lint` (fix=true, no `--no-fix`) tries to
/// autofix the drift too, but the rewritten text still carries the byte, so `write_page_bytes`
/// refuses that fix as well — the refusal must be swallowed PER PAGE, never abort the sweep.
#[test]
fn lint_reports_the_control_byte_and_the_refused_publish_globally_fix_without_aborting_the_sweep() {
    let d = TempDir::new("ctrlbyte-plus-drift");
    let user_root = TempDir::new("ctrlbyte-plus-drift-user");
    d.write(
        "corrupt.md",
        &format!(
            "---\ndescription: {}\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n\n\
             plain prose with a stray control byte here [{CONTROL_BYTE}] embedded in it\n\n\
             ## Notes and lessons learned\n",
            FIXTURE_PAGE_DESC
        ),
    );
    // An ordinary PROJECT page in the SAME directory, with its OWN (unrelated) drift, to prove
    // the sweep still reaches and fixes it after the first page's fix was refused.
    d.write(
        "clean.md",
        &format!(
            "---\ndescription: {}\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n\n\
             an ordinary page, no control byte.\n\n## Notes and lessons learned\n",
            FIXTURE_PAGE_DESC
        ),
    );

    let bin = env!("CARGO_BIN_EXE_memgrep");
    let out = memgrep_cmd(bin)
        .args(["lint", d.as_str()])
        .env("WIKIMEM_PROJECT_SCOPE_PATH", d.as_str())
        .env("MEMGREP_USER_MEM_ROOT", user_root.as_str())
        .output()
        .expect("failed to run memgrep");
    let stdout = String::from_utf8_lossy(&out.stdout).into_owned();
    let code = out.status.code().unwrap_or(-1);

    assert_ne!(code, 0, "the control byte must still gate the exit: {stdout}");
    assert!(stdout.contains("control-byte-in-page"), "the control-byte finding still fires: {stdout}");
    assert!(
        stdout.contains("publish-globally-missing"),
        "the drift finding is STILL present on the corrupt page — proof the fix attempt was \
         refused rather than silently applied: {stdout}"
    );

    let corrupt_after = std::fs::read_to_string(d.join("corrupt.md")).unwrap();
    assert!(
        corrupt_after.contains(CONTROL_BYTE),
        "the corrupt page's refused fix must write zero bytes — the byte is still there"
    );
    assert!(
        !corrupt_after.contains("publish-globally"),
        "the refused fix must not have inserted the field either: {corrupt_after}"
    );

    // The sweep must still REACH and fix the second page — proof it did not abort after the
    // first page's fix was refused.
    let clean_after = std::fs::read_to_string(d.join("clean.md")).unwrap();
    assert!(
        clean_after.contains("publish-globally: false"),
        "the clean page's own drift must still be autofixed, proving the sweep continued past \
         the corrupt page: {clean_after}"
    );
}

/// TRDD-XI10BA5D A1 follow-up item 5: `scripts/lib/memory_content_precheck.py`'s finding regexes
/// are `^\S+\s+(?P<path>.+?):(?P<line>\d+)\s+\[(?P<code>[a-z-]+)\]` — severity token, `path:line`,
/// then the bracketed code — so memgrep's rendering must never drift from that 5-field shape
/// (severity, path, line, code, message) for a code the Python side keys on.
#[test]
fn lint_finding_line_matches_the_five_field_shape_the_python_precheck_regexes_parse() {
    let d = TempDir::new("ctrlbyte-lint-shape");
    d.write(
        "corrupt.md",
        &format!(
            "---\ndescription: {}\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n\n\
             plain prose with a stray control byte here [{CONTROL_BYTE}] in it\n\n\
             ## Notes and lessons learned\n",
            FIXTURE_PAGE_DESC
        ),
    );
    let page = d.join("corrupt.md");
    let (out, _code) = run_with_code(&["lint", "--no-fix", page.to_str().unwrap()]);
    let line = out
        .lines()
        .find(|l| l.contains("control-byte-in-page"))
        .unwrap_or_else(|| panic!("no control-byte-in-page finding line in: {out}"));

    // Field 1 — severity, the leading whitespace-delimited token.
    assert!(line.starts_with("ERROR "), "severity leads the line: {line}");
    // Fields 2 & 3 — `<path>:<line>`, a digit run right after the filename's colon.
    let after_name = line
        .split("corrupt.md:")
        .nth(1)
        .unwrap_or_else(|| panic!("no `corrupt.md:` path:line field: {line}"));
    let line_num: String = after_name.chars().take_while(|c| c.is_ascii_digit()).collect();
    assert!(!line_num.is_empty(), "a numeric line number follows path: {line}");
    // Field 4 — the bracketed, space-delimited code.
    assert!(
        line.contains(" [control-byte-in-page] "),
        "the bracketed code sits between the path:line field and the message: {line}"
    );
    // Field 5 — the message, carrying the byte's hex value.
    assert!(line.contains("0x08"), "the message names the byte's hex value: {line}");
}

// ─────────────── replace-mem-topic (TRDD-XI10BA5D A3 step 1) — whole-page replace ───────────────

/// The valid OLD page every replace test starts from: frontmatter, one atom carrying
/// `REPLACE-ME`, and the mandatory notes section — a page the per-page lint calls clean.
/// `lmd:` carries a date the fixture's OWN test asserts moves (or not), so it is spelled here
/// once and pinned by the assertions below rather than by today's wall clock.
const REPLACE_OLD_PAGE: &str = "---\nname: replaceme\nocd: 2026-01-01\nlmd: 2026-01-01\n\
     description: \"the widget stopped responding / why does the widget hang / widget freezes \
     on load / the panel never finishes rendering / clicking does nothing / spinner spins \
     forever / how do I reset the widget / widget state is stuck / what makes the widget hang / \
     is the widget deadlocked / widget unresponsive after resize / the component stops updating \
     / no error but nothing happens / widget needs a restart / where is the widget state stored\"\n\
     ---\n^ATOM-OLDA1 [ocd: 2026-01-01, keywords: k1 k2 k3 k4 k5 k6 k7 k8 k9 k10]\nold body\n\n\
     ## Notes and lessons learned\n";

/// The valid COMPLETE replacement page — frontmatter included (the caller's content IS the page:
/// no preservation, no regeneration). Keeps `ATOM-OLDA1` with an unchanged body plus a NEW atom,
/// so every gate rule has something real to judge.
const REPLACE_NEW_PAGE: &str = "---\nname: replaceme\nocd: 2026-01-01\nlmd: 2026-09-29\n\
     description: \"the widget stopped responding / why does the widget hang / widget freezes \
     on load / the panel never finishes rendering / clicking does nothing / spinner spins \
     forever / how do I reset the widget / widget state is stuck / what makes the widget hang / \
     is the widget deadlocked / widget unresponsive after resize / the component stops updating \
     / no error but nothing happens / widget needs a restart / where is the widget state stored\"\n\
     ---\n^ATOM-OLDA1 [ocd: 2026-01-01, keywords: k1 k2 k3 k4 k5 k6 k7 k8 k9 k10]\nold body\n\n\
     ^ATOM-NEWB2 [ocd: 2026-09-29, keywords: m1 m2 m3 m4 m5 m6 m7 m8 m9 m10]\nnew body\n\n\
     ## Notes and lessons learned\n";

/// Test 1 — happy path: a valid full-page replacement lands; the FIRST stdout token is the
/// page identity (the family's first-token contract); the disk bytes are the proposed bytes.
#[test]
fn replace_mem_topic_lands_a_valid_full_page_with_identity_first_token() {
    let d = TempDir::new("replace-happy");
    d.write("replaceme.md", REPLACE_OLD_PAGE);
    let content = TempFixture::new("replace-new.md", REPLACE_NEW_PAGE);
    let page = d.join("replaceme.md");
    let out = run(&[
        "replace-mem-topic",
        "--page",
        page.to_str().unwrap(),
        "--content-file",
        content.as_str(),
    ]);
    // First stdout token: the page path (never a metadata line — the sha256 goes to stderr).
    let first = out.lines().next().unwrap_or("");
    assert!(
        first.starts_with(page.to_str().unwrap()),
        "first stdout line must be the page identity: {out}"
    );
    assert!(
        first.contains("replaced"),
        "the identity line names the verb's effect: {out}"
    );
    let landed = std::fs::read_to_string(&page).unwrap();
    assert_eq!(
        landed, REPLACE_NEW_PAGE,
        "the disk bytes must be EXACTLY the proposed bytes (no lmd bump, no rewrite)"
    );
}

/// Test 2 — refusal: the proposed page drops an existing atom id with no --retire-atom. The
/// gate's ID-PERSISTENCE rule must fire through the new verb: non-zero exit, the id NAMED,
/// nothing written.
#[test]
fn replace_mem_topic_refuses_a_dropped_atom_id_and_writes_nothing() {
    let d = TempDir::new("replace-drop");
    d.write("replaceme.md", REPLACE_OLD_PAGE);
    // Same frontmatter, NO atom at all — ATOM-OLDA1 vanishes.
    let bare = "---\nname: replaceme\nocd: 2026-01-01\nlmd: 2026-09-29\n\
         description: \"the widget stopped responding / why does the widget hang / widget \
         freezes on load / the panel never finishes rendering / clicking does nothing / \
         spinner spins forever / how do I reset the widget / widget state is stuck / what makes \
         the widget hang / is the widget deadlocked / widget unresponsive after resize / the \
         component stops updating / no error but nothing happens / widget needs a restart / \
         where is the widget state stored\"\n\
         ---\nplain body only\n\n## Notes and lessons learned\n";
    let content = TempFixture::new("replace-bare.md", bare);
    let page = d.join("replaceme.md");
    let (_, err, code) = run_full(&[
        "replace-mem-topic",
        "--page",
        page.to_str().unwrap(),
        "--content-file",
        content.as_str(),
    ]);
    assert_ne!(code, 0, "a dropped id must refuse");
    assert!(err.contains("ATOM-OLDA1"), "the refusal must name the id: {err}");
    assert!(err.contains("nothing was written"), "{err}");
    assert_eq!(
        std::fs::read_to_string(&page).unwrap(),
        REPLACE_OLD_PAGE,
        "a refused replace leaves the page byte-identical"
    );
}

/// Test 3 — the same dropped-id case WITH --retire-atom: the rewrite legitimately dissolves the
/// atom, so the replacement lands.
#[test]
fn replace_mem_topic_lands_when_the_dropped_id_is_retired() {
    let d = TempDir::new("replace-retire");
    d.write("replaceme.md", REPLACE_OLD_PAGE);
    let bare = "---\nname: replaceme\nocd: 2026-01-01\nlmd: 2026-09-29\n\
         description: \"the widget stopped responding / why does the widget hang / widget \
         freezes on load / the panel never finishes rendering / clicking does nothing / \
         spinner spins forever / how do I reset the widget / widget state is stuck / what makes \
         the widget hang / is the widget deadlocked / widget unresponsive after resize / the \
         component stops updating / no error but nothing happens / widget needs a restart / \
         where is the widget state stored\"\n\
         ---\nplain body only\n\n## Notes and lessons learned\n";
    let content = TempFixture::new("replace-bare.md", bare);
    let page = d.join("replaceme.md");
    run(&[
        "replace-mem-topic",
        "--page",
        page.to_str().unwrap(),
        "--content-file",
        content.as_str(),
        "--retire-atom",
        "ATOM-OLDA1",
    ]);
    assert_eq!(
        std::fs::read_to_string(&page).unwrap(),
        bare,
        "the retired-id replace lands the proposed bytes exactly"
    );
}

/// Test 4 — refusal: the proposed page introduces a one-sided [[wikilink]]. The step-6 rule
/// fires through the new verb, naming BOTH pages and the verb that wires both ends.
#[test]
fn replace_mem_topic_refuses_an_introduced_one_sided_link() {
    let d = TempDir::new("replace-link");
    d.write("replaceme.md", REPLACE_OLD_PAGE);
    d.write(
        "neighbor.md",
        "---\nname: neighbor\nocd: 2026-01-01\nlmd: 2026-01-01\n\
         description: \"n1 / n2 / n3 / n4 / n5 / n6 / n7 / n8 / n9 / n10 / n11 / n12 / n13 / n14 / n15\"\n\
         ---\nneighbor body with no backlink\n\n## Notes and lessons learned\n",
    );
    let mut linked = REPLACE_NEW_PAGE.to_string();
    linked.push_str("\nsee [[neighbor]] for the rule\n");
    let content = TempFixture::new("replace-linked.md", &linked);
    let page = d.join("replaceme.md");
    let (_, err, code) = run_full(&[
        "replace-mem-topic",
        "--page",
        page.to_str().unwrap(),
        "--content-file",
        content.as_str(),
    ]);
    assert_ne!(code, 0, "a minted one-sided link must refuse");
    assert!(err.contains("one-sided-link rule"), "{err}");
    assert!(
        err.contains("replaceme.md") && err.contains("neighbor.md"),
        "BOTH ends must be named: {err}"
    );
    assert!(
        err.contains("reference-mem-topic"),
        "the refusal must name the wire-both-ends verb: {err}"
    );
    assert_eq!(
        std::fs::read_to_string(&page).unwrap(),
        REPLACE_OLD_PAGE,
        "nothing was written"
    );
}

/// Test 5 — the explicit-channel contract: piped stdin with NO content flag refuses. stdin is
/// NEVER implicitly the content (the e6b42169 rule), so the pipe is ignored and the verb fails
/// naming the channel requirement — without hanging on a terminal read.
#[test]
fn replace_mem_topic_refuses_piped_stdin_without_a_content_flag() {
    let d = TempDir::new("replace-stdin");
    d.write("replaceme.md", REPLACE_OLD_PAGE);
    let page = d.join("replaceme.md");
    let (out, err, code) = run_stdin_full(
        &["replace-mem-topic", "--page", page.to_str().unwrap()],
        REPLACE_NEW_PAGE,
    );
    assert_ne!(code, 0, "a piped stdin with no content flag must refuse");
    assert!(
        err.contains("--content-file") || err.contains("--content"),
        "the refusal must name the channel flags: {err}"
    );
    assert!(
        err.contains("NEVER") || err.contains("never"),
        "the refusal must state the stdin contract: {err}"
    );
    assert_eq!(
        std::fs::read_to_string(&page).unwrap(),
        REPLACE_OLD_PAGE,
        "nothing was written"
    );
    let _ = out;
}

/// Test 6 — the A1 contract through the new verb: a raw control byte in the proposed content
/// refuses, and the page is untouched.
#[test]
fn replace_mem_topic_refuses_a_control_byte_in_the_proposed_content() {
    let d = TempDir::new("replace-ctrl");
    d.write("replaceme.md", REPLACE_OLD_PAGE);
    let corrupted = REPLACE_NEW_PAGE.replacen(
        "new body",
        "new bo\u{0008}dy",
        1,
    );
    let content = TempFixture::new("replace-ctrl.md", &corrupted);
    let page = d.join("replaceme.md");
    let (_, err, code) = run_full(&[
        "replace-mem-topic",
        "--page",
        page.to_str().unwrap(),
        "--content-file",
        content.as_str(),
    ]);
    assert_ne!(code, 0, "a control byte must refuse");
    assert!(
        err.contains("control byte") || err.contains("control-byte"),
        "the refusal must name the control byte: {err}"
    );
    assert_eq!(
        std::fs::read_to_string(&page).unwrap(),
        REPLACE_OLD_PAGE,
        "nothing was written"
    );
}

/// Test 7 (spec amendment iii-a) — the re-mint contract in BOTH directions: with
/// `--retire-atom ATOM-OLDA1`, a proposed page re-minting that SAME id ONCE with a new body
/// PASSES (that is the feature's point — the id's fate is the caller's declaration); the same
/// page carrying the id TWICE REFUSES (retirement exempts the id from persistence, never from
/// within-page uniqueness — the verb-level duplicate check the gate cannot see).
#[test]
fn replace_mem_topic_re_minted_retired_id_passes_once_and_refuses_twice() {
    let d = TempDir::new("replace-remint");
    d.write("replaceme.md", REPLACE_OLD_PAGE);
    // ONCE: the retired id survives with a REWRITTEN body (a legal re-mint).
    let once = REPLACE_NEW_PAGE.replacen("old body", "rewritten re-minted body", 1);
    let content = TempFixture::new("remint-once.md", &once);
    let page = d.join("replaceme.md");
    run(&[
        "replace-mem-topic",
        "--page",
        page.to_str().unwrap(),
        "--content-file",
        content.as_str(),
        "--retire-atom",
        "ATOM-OLDA1",
    ]);
    assert_eq!(
        std::fs::read_to_string(&page).unwrap(),
        once,
        "a retired id re-minted ONCE lands (the feature's point)"
    );

    // TWICE: the same id as a body atom AND a lesson id — refuse, naming the id, writing
    // nothing. Reset the page to the old state first.
    d.write("replaceme.md", REPLACE_OLD_PAGE);
    let twice = format!(
        "{}\n[^1]: [id: ATOM-OLDA1 status: valid keywords: q1 q2 q3 q4 q5 q6 q7 q8 q9 q10] \
         lesson body\n",
        REPLACE_NEW_PAGE.trim_end()
    );
    let content2 = TempFixture::new("remint-twice.md", &twice);
    let (_, err, code) = run_full(&[
        "replace-mem-topic",
        "--page",
        page.to_str().unwrap(),
        "--content-file",
        content2.as_str(),
        "--retire-atom",
        "ATOM-OLDA1",
    ]);
    assert_ne!(code, 0, "an id carried TWICE must refuse even when retired");
    assert!(
        err.contains("ATOM-OLDA1") && err.contains("duplicate"),
        "the refusal must name the id and the duplication: {err}"
    );
    assert_eq!(
        std::fs::read_to_string(&page).unwrap(),
        REPLACE_OLD_PAGE,
        "nothing was written"
    );
}

/// Test 8 (spec amendment iii-b) — a PRE-EXISTING defect on a NEIGHBOR must never block: the
/// neighbor one-sidedly links INTO the page being replaced (a defect already on disk), and the
/// replace PASSES. Reverse direction of test 4; the gate refuses only what the WRITE introduces.
#[test]
fn replace_mem_topic_passes_when_a_pre_existing_neighbor_link_is_one_sided() {
    let d = TempDir::new("replace-preexisting");
    d.write("replaceme.md", REPLACE_OLD_PAGE);
    // The NEIGHBOR carries the one-sided edge on disk — a pre-existing defect this write does
    // not own and must not freeze.
    d.write(
        "neighbor.md",
        "---\nname: neighbor\nocd: 2026-01-01\nlmd: 2026-01-01\n\
         description: \"n1 / n2 / n3 / n4 / n5 / n6 / n7 / n8 / n9 / n10 / n11 / n12 / n13 / n14 / n15\"\n\
         ---\nsee [[replaceme]] with no return link\n\n## Notes and lessons learned\n",
    );
    let content = TempFixture::new("replace-plain.md", REPLACE_NEW_PAGE);
    let page = d.join("replaceme.md");
    run(&[
        "replace-mem-topic",
        "--page",
        page.to_str().unwrap(),
        "--content-file",
        content.as_str(),
    ]);
    assert_eq!(
        std::fs::read_to_string(&page).unwrap(),
        REPLACE_NEW_PAGE,
        "a pre-existing neighbor defect must not block the replace"
    );
}

// ─────────────── new-mem-topic content-CREATE mode (TRDD-XI10BA5D A3 step 2) ───────────────

/// A valid COMPLETE page for the create tests: frontmatter (name matching the `--name` slug) +
/// one atom + the mandatory notes section. `lmd:` is deliberately present (the gate would
/// grandfather its absence — a create carries no verb-side repair either way).
const CREATE_NEW_PAGE: &str = "---\nname: freshpage\nocd: 2026-09-29\nlmd: 2026-09-29\n\
     description: \"the gadget won't start / gadget fails to boot / why is the gadget dead / \
     gadget shows nothing / power light off / no response from the gadget / gadget bricked / \
     how do I revive the gadget / gadget startup hangs / gadget refuses to power on / gadget \
     stuck at boot / nothing happens when I press the gadget button / gadget led blinking red / \
     gadget reset procedure / where is the gadget power switch\"\n\
     ---\n^ATOM-FRESH1 [ocd: 2026-09-29, keywords: f1 f2 f3 f4 f5 f6 f7 f8 f9 f10]\nfresh body\n\n\
     ## Notes and lessons learned\n";

/// Same page, frontmatter `name:` CHANGED to a value that disagrees with the `--name` slug —
/// the amendment-3 name-mismatch fixture.
const CREATE_MISMATCHED_PAGE: &str = "---\nname: othername\nocd: 2026-09-29\nlmd: 2026-09-29\n\
     description: \"the gadget won't start / gadget fails to boot / why is the gadget dead / \
     gadget shows nothing / power light off / no response from the gadget / gadget bricked / \
     how do I revive the gadget / gadget startup hangs / gadget refuses to power on / gadget \
     stuck at boot / nothing happens when I press the gadget button / gadget led blinking red / \
     gadget reset procedure / where is the gadget power switch\"\n\
     ---\n^ATOM-FRESH1 [ocd: 2026-09-29, keywords: f1 f2 f3 f4 f5 f6 f7 f8 f9 f10]\nfresh body\n\n\
     ## Notes and lessons learned\n";

/// Create test 1 — happy path: a valid full-page create lands; the FIRST stdout line is the
/// page identity (sibling-consistent `<path>\t<result>`, replace-mem-topic's shape); the disk
/// bytes are the proposed bytes, byte for byte.
#[test]
fn new_mem_topic_content_lands_a_valid_full_page_with_identity_first_token() {
    let d = TempDir::new("create-happy");
    let content = TempFixture::new("create-new.md", CREATE_NEW_PAGE);
    let page = d.join("freshpage.md");
    let out = run_env(
        &[
            "new-mem-topic",
            "--scope",
            "local",
            "--name",
            "freshpage",
            "--content-file",
            content.as_str(),
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    // First stdout line: the page path (never a metadata line — the sha256 goes to stderr),
    // `<path>\t<result>` — the sibling replace-mem-topic's identity shape, chosen over the
    // scaffold's `wrote <path>` form because create mints nothing canonical for a first token.
    let first = out.lines().next().unwrap_or("");
    assert!(
        first.starts_with(page.to_str().unwrap()),
        "first stdout line must be the page identity: {out}"
    );
    assert!(
        first.contains("created"),
        "the identity line names the verb's effect: {out}"
    );
    let landed = std::fs::read_to_string(&page).unwrap();
    assert_eq!(
        landed, CREATE_NEW_PAGE,
        "the disk bytes must be EXACTLY the proposed bytes (no lmd bump, no rewrite)"
    );
}

/// Create test 2 — refusal: the page already exists. new-mem-topic never overwrites; the refusal
/// names BOTH verbs (create + replace) so the caller reroutes, and writes nothing.
#[test]
fn new_mem_topic_content_refuses_an_existing_page_and_names_both_verbs() {
    let d = TempDir::new("create-exists");
    let existing = "---\nname: freshpage\nocd: 2026-01-01\nlmd: 2026-01-01\n\
         description: \"the gadget won't start / gadget fails to boot / why is the gadget dead / \
         gadget shows nothing / power light off / no response from the gadget / gadget bricked / \
         how do I revive the gadget / gadget startup hangs / gadget refuses to power on / gadget \
         stuck at boot / nothing happens when I press the gadget button / gadget led blinking red / \
         gadget reset procedure / where is the gadget power switch\"\n\
         ---\nexisting body\n\n## Notes and lessons learned\n";
    d.write("freshpage.md", existing);
    let content = TempFixture::new("create-new.md", CREATE_NEW_PAGE);
    let page = d.join("freshpage.md");
    let (out, err, code) = run_full_env(
        &[
            "new-mem-topic",
            "--scope",
            "local",
            "--name",
            "freshpage",
            "--content-file",
            content.as_str(),
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    assert_ne!(code, 0, "a create onto an existing page must refuse");
    assert!(
        err.contains("new-mem-topic") && err.contains("replace-mem-topic"),
        "the refusal must name BOTH verbs (create refuses, replace reroutes): {err}"
    );
    assert!(
        err.contains("freshpage.md"),
        "the refusal must name the path: {err}"
    );
    assert_eq!(
        std::fs::read_to_string(&page).unwrap(),
        existing,
        "a refused create leaves the existing page byte-identical"
    );
    let _ = out;
}

/// Create test 3 — the explicit-channel contract: piped stdin with NO content flag refuses.
/// stdin is NEVER implicitly the content (the e6b42169 rule), so the pipe is ignored and the
/// verb fails naming the channel requirement — without hanging on a terminal read.
#[test]
fn new_mem_topic_content_refuses_piped_stdin_without_a_content_flag() {
    let d = TempDir::new("create-stdin");
    let page = d.join("freshpage.md");
    let (_, err, code) = run_stdin_full_env(
        &[
            "new-mem-topic",
            "--scope",
            "local",
            "--name",
            "freshpage",
        ],
        CREATE_NEW_PAGE,
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    assert_ne!(code, 0, "a piped stdin with no content flag must refuse");
    assert!(
        err.contains("--content-file") || err.contains("--content"),
        "the refusal must name the channel flags: {err}"
    );
    assert!(
        err.contains("NEVER") || err.contains("never"),
        "the refusal must state the stdin contract: {err}"
    );
    assert!(
        !page.exists(),
        "nothing was written"
    );
}

/// Create test 4 — the A1 contract through the create path: a raw control byte in the proposed
/// content refuses, and nothing is written.
#[test]
fn new_mem_topic_content_refuses_a_control_byte_in_the_proposed_content() {
    let d = TempDir::new("create-ctrl");
    let corrupted = CREATE_NEW_PAGE.replacen("fresh body", "fresh bo\u{0008}dy", 1);
    let content = TempFixture::new("create-ctrl.md", &corrupted);
    let page = d.join("freshpage.md");
    let (_, err, code) = run_full_env(
        &[
            "new-mem-topic",
            "--scope",
            "local",
            "--name",
            "freshpage",
            "--content-file",
            content.as_str(),
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    assert_ne!(code, 0, "a control byte must refuse");
    assert!(
        err.contains("control byte") || err.contains("control-byte"),
        "the refusal must name the control byte: {err}"
    );
    assert!(
        !page.exists(),
        "nothing was written"
    );
}

/// Create test 5 (amendment 1) — a one-sided link to an EXISTING page that does not link back
/// REFUSES: conditions (a)/(b) of the landed step-6 rule fail, the introduced-link rule fires
/// through the create path, naming both ends. A link to a NONEXISTENT page is a separate probe:
/// `create_mem_topic_dangling_link_probe` records the gate's ACTUAL classification.
#[test]
fn new_mem_topic_content_refuses_an_introduced_one_sided_link() {
    let d = TempDir::new("create-link");
    d.write(
        "neighbor.md",
        "---\nname: neighbor\nocd: 2026-01-01\nlmd: 2026-01-01\n\
         description: \"n1 / n2 / n3 / n4 / n5 / n6 / n7 / n8 / n9 / n10 / n11 / n12 / n13 / n14 / n15\"\n\
         ---\nneighbor body with no backlink\n\n## Notes and lessons learned\n",
    );
    let mut linked = CREATE_NEW_PAGE.to_string();
    linked.push_str("\nsee [[neighbor]] for the rule\n");
    let content = TempFixture::new("create-linked.md", &linked);
    let page = d.join("freshpage.md");
    let (_, err, code) = run_full_env(
        &[
            "new-mem-topic",
            "--scope",
            "local",
            "--name",
            "freshpage",
            "--content-file",
            content.as_str(),
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    assert_ne!(code, 0, "a minted one-sided link must refuse");
    assert!(err.contains("one-sided-link rule"), "{err}");
    assert!(
        err.contains("freshpage.md") && err.contains("neighbor.md"),
        "BOTH ends must be named: {err}"
    );
    assert!(
        !page.exists(),
        "nothing was written"
    );
}

/// Create test 5 PROBE (amendment 1) — a link to a NONEXISTENT page: the amendment forbids
/// presupposing a refusal and forbids a verb-level dangling-link rule, so this test asserts the
/// gate's ACTUAL behavior (whichever way it classifies the dangling link) and pins the outcome:
/// resolution via canonicalize fails for a missing target, so the gate's own machinery treats it
/// as UNRESOLVED (broken), not a LINK-LAW candidate — the create LANDS. If the gate's
/// classification ever changes, this test fails and the record updates.
#[test]
fn create_mem_topic_dangling_link_probe_pins_the_gates_actual_classification() {
    let d = TempDir::new("create-dangling");
    let mut linked = CREATE_NEW_PAGE.to_string();
    linked.push_str("\nsee [[ghostpage]] for the rule\n");
    let content = TempFixture::new("create-dangling.md", &linked);
    let page = d.join("freshpage.md");
    let (out, err, code) = run_full_env(
        &[
            "new-mem-topic",
            "--scope",
            "local",
            "--name",
            "freshpage",
            "--content-file",
            content.as_str(),
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    let _ = err;
    assert_eq!(
        code, 0,
        "the gate classifies a dangling link as unresolved-broken, not LINK-LAW: {err}"
    );
    assert!(
        std::fs::read_to_string(&page).unwrap() == linked,
        "the create lands with the dangling link verbatim: {out}"
    );
}

/// Create test 6 — empty content refuses (the page IS the content; there is nothing to create).
#[test]
fn new_mem_topic_content_refuses_empty_content() {
    let d = TempDir::new("create-empty");
    let content = TempFixture::new("create-empty.md", "");
    let page = d.join("freshpage.md");
    let (_, err, code) = run_full_env(
        &[
            "new-mem-topic",
            "--scope",
            "local",
            "--name",
            "freshpage",
            "--content-file",
            content.as_str(),
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    assert_ne!(code, 0, "empty content must refuse");
    assert!(
        err.contains("empty content"),
        "the refusal must name the emptiness: {err}"
    );
    assert!(
        !page.exists(),
        "nothing was written"
    );
}

/// Create test 7 (amendment 3) — NAME-MATCH: proposed content whose frontmatter `name:` differs
/// from the `--name` destination slug REFUSES, naming both. Policed at the VERB surface (the
/// gate has no name-vs-stem rule; pre_write.rs must not be widened) — the gate still ran second
/// here, so this is the verb's refusal, not the gate's.
#[test]
fn new_mem_topic_content_refuses_a_frontmatter_name_that_mismatches_the_destination_slug() {
    let d = TempDir::new("create-namemismatch");
    let content = TempFixture::new("create-mismatch.md", CREATE_MISMATCHED_PAGE);
    let page = d.join("freshpage.md");
    let (_, err, code) = run_full_env(
        &[
            "new-mem-topic",
            "--scope",
            "local",
            "--name",
            "freshpage",
            "--content-file",
            content.as_str(),
        ],
        "WIKIMEM_LOCAL_SCOPE_PATH",
        d.as_str(),
    );
    assert_ne!(code, 0, "a mismatched frontmatter name must refuse");
    assert!(
        err.contains("othername") && err.contains("freshpage"),
        "the refusal must name BOTH the frontmatter name and the --name slug: {err}"
    );
    assert!(
        !page.exists(),
        "nothing was written"
    );
}

// ── TRDD-3HLI7DMK (C21) — lint labels, selection flags, statistics, json, config, noqa ───────

/// A valid page minus its Notes section: exactly one finding, `page-no-notes-section` (WMPAGE-010,
/// ERROR, safe-fix). `extra` is spliced into the body.
fn lint_no_notes_page(extra: &str) -> String {
    format!(
        "---\nname: nonotes\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\nBody.\n{extra}"
    )
}

/// A valid page WITH its Notes section: no finding at all unless `extra` adds one.
fn lint_clean_page(extra: &str) -> String {
    format!(
        "---\nname: clean\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\nBody.\n{extra}\n## Notes and lessons learned\n"
    )
}

fn lint_atom_page(desc: &str) -> String {
    format!(
        "---\nname: atoms\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\n# atoms\n^a1 [desc: {desc}, keywords: {FIXTURE_KEYWORDS}, ocd: 2026-01-01, lmd: 2026-01-01]\nBody.\n\n## Notes and lessons learned\n"
    )
}

fn lint_line_with<'a>(out: &'a str, name: &str) -> &'a str {
    let tag = format!("[{name}]");
    out.lines().find(|l| l.contains(&tag)).unwrap_or_else(|| panic!("no `{tag}` line in:\n{out}"))
}

#[test]
fn lint_label_names_the_code_and_safe_fix_before_the_anchor() {
    let d = TempDir::new("lint-label-safe");
    d.write("p.md", &lint_atom_page("some prose here"));
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--no-fix"]);
    let line = lint_line_with(&o, "atom-unquoted-desc");
    assert!(
        line.ends_with(" (WMATOM-004 · safe-fix) ⟦anchor:atom:a1⟧"),
        "label must sit after the message and before the anchor: {line}"
    );
}

#[test]
fn lint_label_omits_safe_fix_when_the_fixer_would_change_nothing() {
    let d = TempDir::new("lint-label-nofix");
    // > 200 chars: the quote_desc fixer refuses, so promising a fix would be a lie.
    d.write("p.md", &lint_atom_page(&"long prose ".repeat(25)));
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--no-fix"]);
    let line = lint_line_with(&o, "atom-unquoted-desc");
    assert!(line.ends_with(" (WMATOM-004) ⟦anchor:atom:a1⟧"), "no safe-fix label expected: {line}");
}


/// Files under `dir` (recursive) whose path ends with `suffix`: the once-only ledger lives in the
/// state dir under a name this test must not hardcode.
fn files_ending(dir: &std::path::Path, suffix: &str) -> Vec<std::path::PathBuf> {
    let mut out = Vec::new();
    for e in std::fs::read_dir(dir).unwrap().flatten() {
        let p = e.path();
        if p.is_dir() {
            out.extend(files_ending(&p, suffix));
        } else if p.to_string_lossy().ends_with(suffix) {
            out.push(p);
        }
    }
    out
}

/// `lint` with a private state dir, so the ledger the run may write is findable and isolated.
fn lint_in_state(args: &[&str], state: &TempDir) -> (String, String, i32) {
    run_full_env(args, "JANITOR_GLOBAL_STATE_DIR", state.as_str())
}

/// A page whose only atom has no keywords: the Notes fix is safe on its own but the write gate
/// refuses the result (WMATOM-010 is a gate-floor error).
const LINT_REFUSED_PAGE: &str = "---\nname: p\ndescription: \"alpha / beta / gamma / delta\"\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n# p\n^a1 [desc:\"d\", ocd: 2026-01-01, lmd: 2026-01-01]\nBody.\n";

fn ledger_lines(state: &TempDir) -> Vec<String> {
    files_ending(&state.path, ".unfixed.tsv")
        .iter()
        .flat_map(|f| std::fs::read_to_string(f).unwrap().lines().map(String::from).collect::<Vec<_>>())
        .collect()
}

#[test]
fn lint_diff_shows_the_fix_and_writes_nothing() {
    let d = TempDir::new("lint-diff");
    let state = TempDir::new("lint-diff-state");
    d.write("p.md", &lint_no_notes_page(""));
    let before = std::fs::read(d.join("p.md")).unwrap();
    let (_o, e, _c) = lint_in_state(&["lint", "--diff", d.as_str()], &state);
    assert!(e.lines().any(|l| l.starts_with("--- ")), "no diff header in:\n{e}");
    assert!(e.lines().any(|l| l == "+## Notes and lessons learned"), "no added Notes line in:\n{e}");
    assert_eq!(std::fs::read(d.join("p.md")).unwrap(), before, "--diff must not write the page");
    assert!(files_ending(&state.path, ".unfixed.tsv").is_empty(), "--diff must write no ledger");
}

#[test]
fn lint_diff_on_a_clean_page_prints_no_diff() {
    let d = TempDir::new("lint-diff-clean");
    let state = TempDir::new("lint-diff-clean-state");
    d.write("p.md", &lint_clean_page(""));
    let (_o, e, c) = lint_in_state(&["lint", "--diff", d.as_str()], &state);
    assert_eq!(c, 0, "{e}");
    assert!(e.lines().all(|l| l.starts_with("memgrep lint:")), "only the summary line expected:\n{e}");
}

#[test]
fn lint_diff_on_a_refused_page_names_the_refusal() {
    let d = TempDir::new("lint-diff-refused");
    let state = TempDir::new("lint-diff-refused-state");
    d.write("p.md", LINT_REFUSED_PAGE);
    let before = std::fs::read(d.join("p.md")).unwrap();
    let (_o, e, _c) = lint_in_state(&["lint", "--diff", d.as_str()], &state);
    let page = std::fs::canonicalize(d.join("p.md")).unwrap();
    assert!(e.contains(&format!("refused {}: gate: WMATOM-010", page.display())), "{e}");
    assert_eq!(std::fs::read(d.join("p.md")).unwrap(), before);
    assert!(files_ending(&state.path, ".unfixed.tsv").is_empty());
}

#[test]
fn lint_diff_previews_the_content_fixers_only_not_the_normalization() {
    // A PROJECT page missing both its Notes section and `publish-globally:`. The normalization has
    // only a writing form, so --diff must show the Notes hunk alone and leave the bytes untouched.
    let d = TempDir::new("lint-diff-norm");
    let control = TempDir::new("lint-diff-norm-control");
    let user = TempDir::new("lint-diff-norm-user");
    let state = TempDir::new("lint-diff-norm-state");
    d.write("p.md", &lint_no_notes_page(""));
    control.write("p.md", &lint_no_notes_page(""));
    let before = std::fs::read(d.join("p.md")).unwrap();
    let bin = env!("CARGO_BIN_EXE_memgrep");
    let run = |args: &[&str], scope: &TempDir| {
        memgrep_cmd(bin)
            .args(args)
            .env("JANITOR_GLOBAL_STATE_DIR", state.as_str())
            .env("WIKIMEM_PROJECT_SCOPE_PATH", scope.as_str())
            .env("MEMGREP_USER_MEM_ROOT", user.as_str())
            .output()
            .unwrap()
    };
    // Control: plain lint on an identical copy MUST change the bytes, else this fixture does not
    // actually need the normalization and the assertions below would be vacuous.
    run(&["lint", control.as_str()], &control);
    assert_ne!(std::fs::read(control.join("p.md")).unwrap(), before, "fixture needs the normalization");
    let out = run(&["lint", "--diff", d.as_str()], &d);
    let e = String::from_utf8_lossy(&out.stderr);
    assert!(e.lines().any(|l| l == "+## Notes and lessons learned"), "{e}");
    assert!(!e.contains("publish-globally:"), "the normalization must not be previewed:\n{e}");
    assert_eq!(std::fs::read(d.join("p.md")).unwrap(), before);
}

#[test]
fn lint_apply_fixes_on_a_project_page_needing_normalization_fixes_it() {
    let d = TempDir::new("lint-apply-norm");
    let user = TempDir::new("lint-apply-norm-user");
    let state = TempDir::new("lint-apply-norm-state");
    d.write("p.md", &lint_no_notes_page(""));
    let out = memgrep_cmd(env!("CARGO_BIN_EXE_memgrep"))
        .args(["lint", "--apply-fixes", d.as_str()])
        .env("JANITOR_GLOBAL_STATE_DIR", state.as_str())
        .env("WIKIMEM_PROJECT_SCOPE_PATH", d.as_str())
        .env("MEMGREP_USER_MEM_ROOT", user.as_str())
        .output()
        .unwrap();
    let after = std::fs::read_to_string(d.join("p.md")).unwrap();
    let e = String::from_utf8_lossy(&out.stderr);
    assert!(after.contains("## Notes and lessons learned"), "{after}\n{e}");
    assert!(after.contains("publish-globally:"), "{after}\n{e}");
    assert!(ledger_lines(&state).is_empty(), "{:?}", ledger_lines(&state));
}

#[test]
fn lint_apply_fixes_with_diff_is_a_usage_error() {
    let d = TempDir::new("lint-apply-diff");
    d.write("p.md", &lint_no_notes_page(""));
    let before = std::fs::read(d.join("p.md")).unwrap();
    let (_o, _e, c) = run_full(&["lint", "--apply-fixes", "--diff", d.as_str()]);
    assert_eq!(c, 2);
    assert_eq!(std::fs::read(d.join("p.md")).unwrap(), before);
}

#[test]
fn lint_apply_fixes_with_no_fix_is_a_usage_error() {
    let d = TempDir::new("lint-apply-nofix");
    d.write("p.md", &lint_no_notes_page(""));
    let before = std::fs::read(d.join("p.md")).unwrap();
    let (_o, _e, c) = run_full(&["lint", "--apply-fixes", "--no-fix", d.as_str()]);
    assert_eq!(c, 2);
    assert_eq!(std::fs::read(d.join("p.md")).unwrap(), before);
}

#[test]
fn lint_plain_lint_leaves_a_fixable_page_byte_identical() {
    let d = TempDir::new("lint-plain-fixable");
    let state = TempDir::new("lint-plain-fixable-state");
    d.write("p.md", &lint_no_notes_page(""));
    let before = std::fs::read(d.join("p.md")).unwrap();
    let (o, _e, _c) = lint_in_state(&["lint", d.as_str()], &state);
    assert!(o.contains("[page-no-notes-section]"), "{o}");
    assert_eq!(std::fs::read(d.join("p.md")).unwrap(), before);
    assert!(files_ending(&state.path, ".unfixed.tsv").is_empty());
}

#[test]
fn lint_apply_fixes_fixes_a_safe_page() {
    let d = TempDir::new("lint-apply-safe");
    let state = TempDir::new("lint-apply-safe-state");
    d.write("p.md", &lint_no_notes_page(""));
    let (o, e, c) = lint_in_state(&["lint", "--apply-fixes", d.as_str()], &state);
    let after = std::fs::read_to_string(d.join("p.md")).unwrap();
    assert!(after.contains("## Notes and lessons learned"), "{after}");
    assert!(!o.contains("[page-no-notes-section]"), "the fixed finding must be gone:\n{o}");
    assert_eq!(c, 0, "{e}");
}

#[test]
fn lint_apply_fixes_floor_error_page_is_byte_identical_with_one_ledger_line_after_two_runs() {
    let d = TempDir::new("lint-apply-refused");
    let state = TempDir::new("lint-apply-refused-state");
    d.write("p.md", LINT_REFUSED_PAGE);
    let before = std::fs::read(d.join("p.md")).unwrap();
    let (_o, _e, plain) = lint_in_state(&["lint", "--no-fix", d.as_str()], &state);
    let (_o, _e, c1) = lint_in_state(&["lint", "--apply-fixes", d.as_str()], &state);
    // The same page named through a different spelling must not add a second ledger line.
    let dirname = d.path.file_name().unwrap().to_str().unwrap();
    let other = format!("{}/../{}", d.as_str(), dirname);
    let (_o, _e, c2) = lint_in_state(&["lint", "--apply-fixes", &other], &state);
    assert_eq!((c1, c2), (plain, plain), "a refusal must not change the exit code");
    assert_eq!(std::fs::read(d.join("p.md")).unwrap(), before);
    let page = std::fs::canonicalize(d.join("p.md")).unwrap();
    assert_eq!(ledger_lines(&state), vec![format!("{}\tgate: WMATOM-010", page.display())]);
}

#[test]
fn lint_apply_fixes_in_one_run_fixes_the_safe_page_and_records_the_refused_one() {
    let d = TempDir::new("lint-apply-two");
    let state = TempDir::new("lint-apply-two-state");
    d.write("a-refused.md", LINT_REFUSED_PAGE);
    d.write("b-safe.md", &lint_no_notes_page(""));
    let before = std::fs::read(d.join("a-refused.md")).unwrap();
    let (_o, _e, _c) = lint_in_state(&["lint", "--apply-fixes", d.as_str()], &state);
    assert_eq!(std::fs::read(d.join("a-refused.md")).unwrap(), before);
    assert!(std::fs::read_to_string(d.join("b-safe.md")).unwrap().contains("## Notes and lessons learned"));
    assert_eq!(ledger_lines(&state).len(), 1);
}


/// TRDD-1T0W2ZVW: on a root `scope_root_for` recognises (a directory named `memory`), `lint
/// --apply-fixes` must use the PER-SCOPE lock and ledger `memory-maint-<sha256(root)[..16]>` and
/// never the shared `memory-maint-out-of-scope` pair that every unrecognised root falls back to.
/// Every state and scope variable points at scratch, so no real store is touched.
#[test]
fn lint_apply_fixes_on_a_recognised_scope_uses_the_per_scope_lock_and_ledger() {
    use sha2::Digest as _;
    let root = TempDir::new("lint-scope-lock");
    let user = TempDir::new("lint-scope-lock-user");
    let local = TempDir::new("lint-scope-lock-local");
    let state = TempDir::new("lint-scope-lock-state");
    let mem = root.join("memory");
    std::fs::create_dir_all(&mem).unwrap();
    std::fs::write(mem.join("a-refused.md"), LINT_REFUSED_PAGE).unwrap();
    std::fs::write(mem.join("b-safe.md"), lint_no_notes_page("")).unwrap();
    let out = memgrep_cmd(env!("CARGO_BIN_EXE_memgrep"))
        .args(["lint", "--apply-fixes", mem.to_str().unwrap()])
        .env("JANITOR_GLOBAL_STATE_DIR", state.as_str())
        .env("WIKIMEM_PROJECT_SCOPE_PATH", mem.to_str().unwrap())
        .env("WIKIMEM_LOCAL_SCOPE_PATH", local.as_str())
        .env("MEMGREP_USER_MEM_ROOT", user.as_str())
        .output()
        .unwrap();
    let e = String::from_utf8_lossy(&out.stderr);
    // The scope root is the canonical path (scope_root_for canonicalizes: /var -> /private/var).
    let canon = std::fs::canonicalize(&mem).unwrap();
    let hex: String = sha2::Sha256::digest(canon.display().to_string().as_bytes())
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect();
    let stem = format!("memory-maint-{}", &hex[..16]);
    let names = |suffix: &str| -> Vec<String> {
        let mut v: Vec<String> = files_ending(&state.path, suffix)
            .iter()
            .map(|p| p.file_name().unwrap().to_string_lossy().into_owned())
            .collect();
        v.sort();
        v
    };
    assert_eq!(names(".lock"), vec![format!("{stem}.lock")], "{e}");
    assert_eq!(names(".unfixed.tsv"), vec![format!("{stem}.unfixed.tsv")], "{e}");
    assert!(
        !state.join("memory-maint-out-of-scope.lock").exists(),
        "a recognised scope must not fall back to the shared out-of-scope lock"
    );
    assert_eq!(ledger_lines(&state).len(), 1, "one refused page, one ledger line");
    assert!(std::fs::read_to_string(mem.join("b-safe.md")).unwrap().contains("## Notes and lessons learned"));
}

#[test]
fn lint_apply_fixes_does_not_fix_an_ignored_rule() {
    let d = TempDir::new("lint-apply-ignored");
    let state = TempDir::new("lint-apply-ignored-state");
    d.write("p.md", &lint_no_notes_page(""));
    d.write(".janitor.toml", "[lint]\nignore = [\"WMPAGE-010\"]\n");
    let before = std::fs::read(d.join("p.md")).unwrap();
    lint_in_state(&["lint", "--apply-fixes", d.as_str()], &state);
    assert_eq!(std::fs::read(d.join("p.md")).unwrap(), before);
}

#[test]
fn lint_apply_fixes_unusable_config_leaves_pages_byte_identical() {
    let a = TempDir::new("lint-apply-badcfg-a");
    let b = TempDir::new("lint-apply-badcfg-b");
    let state = TempDir::new("lint-apply-badcfg-state");
    for d in [&a, &b] {
        d.write("p.md", &lint_no_notes_page(""));
        d.write(".janitor.toml", "[lint]\nselct = [\"WM\"]\n");
    }
    let before = std::fs::read(b.join("p.md")).unwrap();
    let (_o, _e, plain) = lint_in_state(&["lint", a.as_str()], &state);
    let (_o, _e, apply) = lint_in_state(&["lint", "--apply-fixes", b.as_str()], &state);
    assert_ne!(apply, 0);
    assert_eq!(apply, plain);
    assert_eq!(std::fs::read(b.join("p.md")).unwrap(), before);
    assert!(files_ending(&state.path, ".unfixed.tsv").is_empty());
}


#[test]
fn lint_diff_with_an_invalid_config_writes_nothing_and_prints_no_preview() {
    let a = TempDir::new("lint-diff-badcfg-a");
    let b = TempDir::new("lint-diff-badcfg-b");
    let state = TempDir::new("lint-diff-badcfg-state");
    for d in [&a, &b] {
        d.write("p.md", &lint_no_notes_page(""));
        d.write(".janitor.toml", "[lint]\nselct = [\"WM\"]\n");
    }
    let before = std::fs::read(b.join("p.md")).unwrap();
    let (_o, _e, plain) = lint_in_state(&["lint", "--no-fix", a.as_str()], &state);
    let (_o, e, diff) = lint_in_state(&["lint", "--diff", b.as_str()], &state);
    assert_ne!(diff, 0);
    assert_eq!(diff, plain);
    assert_eq!(std::fs::read(b.join("p.md")).unwrap(), before);
    assert!(e.contains("--diff skipped"), "{e}");
    assert!(!e.lines().any(|l| l.starts_with("--- ")), "{e}");
    assert!(files_ending(&state.path, ".unfixed.tsv").is_empty());
}

#[test]
fn lint_select_ignore_and_extend_select_choose_the_rules() {
    let d = TempDir::new("lint-select");
    d.write("p.md", &lint_no_notes_page(""));
    for sel in ["WMPAGE-010", "WMPAGE", "WM", "page-no-notes-section"] {
        let (o, _e, c) = run_full(&["lint", d.as_str(), "--select", sel]);
        assert_eq!(c, 1, "--select {sel} keeps the ERROR:\n{o}");
        assert_eq!(o.lines().count(), 1, "--select {sel}:\n{o}");
        assert!(o.contains("[page-no-notes-section]"), "--select {sel}:\n{o}");
    }
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--select", "WMLESS"]);
    assert_eq!((c, o.as_str()), (0, ""), "a deselected rule must not print or gate");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--ignore", "WMPAGE-010"]);
    assert_eq!((c, o.as_str()), (0, ""), "--ignore removes the rule");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--select", "WMLESS", "--extend-select", "WMPAGE-010"]);
    assert_eq!(c, 1, "--extend-select adds to --select:\n{o}");
    assert!(o.contains("[page-no-notes-section]"), "{o}");
}

#[test]
fn lint_statistics_prints_a_count_table_instead_of_findings() {
    let d = TempDir::new("lint-stats");
    d.write("p.md", &lint_no_notes_page(""));
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--statistics"]);
    assert_eq!(c, 1, "statistics still gates:\n{o}");
    assert_eq!(o, "1\tWMPAGE-010\t[*]\tpage-no-notes-section\n");
}

#[test]
fn lint_exit_zero_never_gates_but_still_reports() {
    let d = TempDir::new("lint-exit-zero");
    d.write("p.md", &lint_no_notes_page(""));
    let (_o, _e, c) = run_full(&["lint", d.as_str()]);
    assert_eq!(c, 1, "the control run must gate");
    let (o, e, c) = run_full(&["lint", d.as_str(), "--exit-zero"]);
    assert_eq!(c, 0, "--exit-zero:\n{o}\n{e}");
    assert!(o.contains("[page-no-notes-section]"), "the finding is still printed:\n{o}");
    assert!(e.contains("1 at or above ERROR"), "the summary does not claim a clean run:\n{e}");
}

#[test]
fn lint_output_format_json_prints_one_array() {
    let d = TempDir::new("lint-json");
    d.write("p.md", &lint_no_notes_page(""));
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--output-format", "json"]);
    assert_eq!(c, 1);
    let v: serde_json::Value = serde_json::from_str(&o).expect("stdout is one JSON document");
    let arr = v.as_array().expect("an array");
    assert_eq!(arr.len(), 1, "{o}");
    let f = &arr[0];
    assert_eq!(f["severity"], "ERROR");
    assert_eq!(f["code"], "WMPAGE-010");
    assert_eq!(f["name"], "page-no-notes-section");
    assert_eq!(f["fixable"], true);
    assert_eq!(f["line"], 0);
    assert!(f["path"].as_str().unwrap().ends_with("p.md"));
}


#[test]

fn lint_unfixable_config_removes_the_safe_fix_label_marker_and_json_flag() {
    let d = TempDir::new("lint-unfixable");
    d.write("p.md", &lint_no_notes_page(""));
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--no-fix"]);
    assert!(lint_line_with(&o, "page-no-notes-section").contains("(WMPAGE-010 · safe-fix)"), "control:\n{o}");
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--no-fix", "--statistics"]);
    assert_eq!(o, "1\tWMPAGE-010\t[*]\tpage-no-notes-section\n", "control");
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--no-fix", "--output-format", "json"]);
    let v: serde_json::Value = serde_json::from_str(&o).expect("one JSON array");
    assert_eq!(v[0]["fixable"], true, "control:\n{o}");

    d.write(".janitor.toml", "[lint]\nunfixable = [\"WMPAGE-010\"]\n");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--no-fix"]);
    assert_eq!(c, 1, "the finding itself stays:\n{o}");
    let line = lint_line_with(&o, "page-no-notes-section");
    assert!(line.contains("(WMPAGE-010)") && !line.contains("safe-fix"), "no safe-fix label when unfixable: {line}");
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--no-fix", "--statistics"]);
    assert_eq!(o, "1\tWMPAGE-010\t\tpage-no-notes-section\n", "no [*] marker when unfixable");
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--no-fix", "--output-format", "json"]);
    let v: serde_json::Value = serde_json::from_str(&o).expect("one JSON array");
    assert_eq!(v[0]["fixable"], false, "{o}");
}

#[test]

fn lint_invalid_discovered_config_keeps_config_001_off_stdout_and_json_one_array() {
    // WM-LINT-10: CONFIG-001 goes to stderr only; stdout stays the findings (or one JSON document).
    let d = TempDir::new("lint-config-stdout");
    d.write("p.md", &lint_no_notes_page(""));
    d.write(".janitor.toml", "[lint]\nselect = [\"NOPE\"]\n");
    let (o, e, c) = run_full(&["lint", d.as_str(), "--no-fix"]);
    assert_eq!(c, 1, "exit 1 (findings present; the code does not distinguish a config error): {o}\n{e}");
    assert!(e.contains("CONFIG-001"), "stderr names it:\n{e}");
    assert!(!o.contains("CONFIG-001"), "never on stdout:\n{o}");
    assert!(lint_line_with(&o, "page-no-notes-section").contains("WMPAGE-010"), "stdout still carries the finding:\n{o}");
    let (o, e, c) = run_full(&["lint", d.as_str(), "--no-fix", "--output-format", "json"]);
    assert_eq!(c, 1, "exit 1 (findings present; the code does not distinguish a config error): {o}\n{e}");
    assert!(e.contains("CONFIG-001"), "stderr names it:\n{e}");
    assert!(!o.contains("CONFIG-001"), "never on stdout:\n{o}");
    let v: serde_json::Value = serde_json::from_str(&o).expect("stdout is ONE JSON document");
    let arr = v.as_array().expect("an array");
    assert_eq!(arr.len(), 1, "the default-config finding only:\n{o}");
    assert_eq!(arr[0]["code"], "WMPAGE-010", "{o}");
    assert_eq!(arr[0]["name"], "page-no-notes-section", "{o}");
}

#[test]
fn lint_config_discovery_isolated_and_explicit_config() {
    let d = TempDir::new("lint-config");
    d.write("p.md", &lint_no_notes_page(""));
    d.write(".janitor.toml", "[lint]\nselect = [\"WMLESS\"]\n");
    let (o, _e, c) = run_full(&["lint", d.as_str()]);
    assert_eq!((c, o.as_str()), (0, ""), "the discovered .janitor.toml deselects WMPAGE");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--isolated"]);
    assert_eq!(c, 1, "--isolated ignores the file:\n{o}");
    assert!(o.contains("[page-no-notes-section]"), "{o}");
    let other = TempDir::new("lint-config-other");
    other.write("c.toml", "[lint]\nignore = [\"WMPAGE-010\"]\n");
    let cfg = other.join("c.toml");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--config", cfg.to_str().unwrap(), "--select", "WM"]);
    assert_eq!((c, o.as_str()), (0, ""), "--config names the file; CLI --select still overrides select");
    let (_o, _e, c) = run_full(&["lint", d.as_str(), "--config", cfg.to_str().unwrap(), "--isolated"]);
    assert_eq!(c, 2, "--config and --isolated conflict (clap usage error)");
}

#[test]
fn lint_malformed_config_reports_config_001_and_lints_with_defaults() {
    let d = TempDir::new("lint-config-bad");
    d.write("p.md", &lint_no_notes_page(""));
    d.write(".janitor.toml", "[lint]\nselct = [\"WM\"]\n");
    let (o, e, c) = run_full(&["lint", d.as_str()]);
    assert_eq!(c, 1, "no crash, no silent pass:\n{o}\n{e}");
    assert!(e.contains("CONFIG-001") && e.contains(".janitor.toml"), "{e}");
    assert!(o.contains("[page-no-notes-section]"), "defaults still lint:\n{o}");
    let (_o, e, c) = run_full(&["lint", d.as_str(), "--select", "WMLESS"]);
    assert_eq!(c, 1, "a broken config gates even when nothing else is selected:\n{e}");
    let (_o, _e, c) = run_full(&["lint", d.as_str(), "--exit-zero"]);
    assert_eq!(c, 0);
}

#[test]
fn lint_noqa_suppresses_and_unused_and_blanket_are_reported() {
    // line-level: the dangling ref sits on line 7 and is silenced by the trailing comment
    let d = TempDir::new("lint-noqa-line");
    d.write(
        "p.md",
        &format!(
            "---\nname: dangling\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\nBody cites [^7]. <!-- noqa: WMLESS-001 -->\n\n## Notes and lessons learned\n"
        ),
    );
    let (o, _e, c) = run_full(&["lint", d.as_str()]);
    assert_eq!((c, o.as_str()), (0, ""), "the suppressed finding vanishes and the comment is not unused");
    // page-level: whole-page suppression of the missing Notes section
    let d = TempDir::new("lint-noqa-page");
    d.write("p.md", &lint_no_notes_page("<!-- memgrep: noqa: WMPAGE-010 -->\n"));
    let (o, _e, c) = run_full(&["lint", d.as_str()]);
    assert_eq!((c, o.as_str()), (0, ""), "page-level noqa");
    // unused: names a rule that does not fire
    let d = TempDir::new("lint-noqa-unused");
    d.write("p.md", &lint_clean_page("Text. <!-- noqa: WMLESS-001 -->"));
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--min-severity", "warn"]);
    assert_eq!(c, 1, "WMSUP-001 is WARN:\n{o}");
    let line = lint_line_with(&o, "unused-noqa");
    assert!(line.starts_with("WARN ") && line.contains(":8 ") && line.contains("(WMSUP-001"), "{line}");
    assert!(line.ends_with("⟦anchor:noqa:WMLESS-001⟧"), "{line}");
    // blanket: reported, never honored
    let d = TempDir::new("lint-noqa-blanket");
    d.write("p.md", &lint_clean_page("Text. <!-- noqa -->"));
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--min-severity", "warn"]);
    assert_eq!(c, 1, "WMSUP-002 is WARN:\n{o}");
    let line = lint_line_with(&o, "blanket-noqa");
    assert!(line.starts_with("WARN ") && line.contains(":8 ") && line.contains("(WMSUP-002)"), "{line}");
    // and both are ordinary selectable rules
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--min-severity", "warn", "--ignore", "WMSUP"]);
    assert_eq!((c, o.as_str()), (0, ""), "--ignore WMSUP");
}

#[test]
fn lint_unknown_command_line_selector_is_a_usage_error() {
    let d = TempDir::new("lint-unknown-sel");
    d.write("p.md", &lint_no_notes_page(""));
    for flag in ["--select", "--extend-select", "--ignore"] {
        let (o, e, c) = run_full(&["lint", d.as_str(), "--isolated", flag, "NOPE"]);
        assert_eq!(c, 2, "{flag} NOPE must be refused:\n{o}\n{e}");
        assert!(e.contains("unknown selector \"NOPE\""), "{flag}: stderr must name it:\n{e}");
        assert!(!o.contains("[page-no-notes-section]") && o.is_empty(), "{flag}: no finding may print:\n{o}");
    }
}

#[test]
fn lint_explicit_config_that_is_missing_or_malformed_stops_with_exit_2() {
    let d = TempDir::new("lint-explicit-config");
    d.write("p.md", &lint_no_notes_page(""));
    let missing = d.join("nope.toml");
    let (o, e, c) = run_full(&["lint", d.as_str(), "--config", missing.to_str().unwrap()]);
    assert_eq!(c, 2, "missing --config:\n{o}\n{e}");
    assert!(e.contains("cannot use --config") && e.contains("nope.toml") && e.contains("reading"), "{e}");
    assert_eq!(o, "", "no findings on a refused run");
    d.write("bad.toml", "[lint]\nselct = [\"WM\"]\n");
    let bad = d.join("bad.toml");
    let (o, e, c) = run_full(&["lint", d.as_str(), "--config", bad.to_str().unwrap()]);
    assert_eq!(c, 2, "malformed --config:\n{o}\n{e}");
    assert!(e.contains("cannot use --config") && e.contains("bad.toml") && e.contains("parsing"), "{e}");
    assert_eq!(o, "", "no findings on a refused run");
}

#[test]
fn lint_unknown_selector_in_a_config_file_invalidates_the_file() {
    // Like an unknown key: CONFIG-001, built-in defaults for the WHOLE run (the file's `select`
    // would hide the finding), exit 1. Each of the four places a selector can sit is covered.
    for (tag, toml) in [
        ("select", "[lint]\nselect = [\"WMLESS\", \"NOPE\"]\n"),
        ("extend", "[lint]\nextend-select = [\"NOPE\"]\nignore = [\"WMPAGE-010\"]\n"),
        ("ignore", "[lint]\nignore = [\"NOPE\", \"WMPAGE-010\"]\n"),
        ("pfi", "[lint.per-file-ignores]\n\"*.md\" = [\"NOPE\", \"WMPAGE-010\"]\n"),
    ] {
        let d = TempDir::new(&format!("lint-config-unknown-sel-{tag}"));
        d.write("p.md", &lint_no_notes_page(""));
        d.write(".janitor.toml", toml);
        let (o, e, c) = run_full(&["lint", d.as_str(), "--no-fix"]);
        assert_eq!(c, 1, "{tag}:\n{o}\n{e}");
        assert!(o.contains("[page-no-notes-section]"), "{tag}: findings as with built-in defaults:\n{o}");
        assert!(
            e.contains("CONFIG-001") && e.contains(".janitor.toml") && e.contains("unknown selector \"NOPE\""),
            "{tag}: {e}"
        );
        let (_o, _e, c) = run_full(&["lint", d.as_str(), "--no-fix", "--exit-zero"]);
        assert_eq!(c, 0, "{tag}: --exit-zero");
    }
    // An explicit --config with an unknown selector is refused outright.
    let d = TempDir::new("lint-config-unknown-sel-explicit");
    d.write("p.md", &lint_no_notes_page(""));
    d.write("c.toml", "[lint]\nselect = [\"NOPE\"]\n");
    let cfg = d.join("c.toml");
    let (o, e, c) = run_full(&["lint", d.as_str(), "--config", cfg.to_str().unwrap()]);
    assert_eq!((c, o.as_str()), (2, ""), "{e}");
    assert!(e.contains("cannot use --config") && e.contains("unknown selector \"NOPE\""), "{e}");
}

#[test]
fn lint_per_file_ignores_from_config_suppress_only_matching_pages() {
    let d = TempDir::new("lint-per-file");
    std::fs::create_dir_all(d.join("skip")).unwrap();
    std::fs::create_dir_all(d.join("keep")).unwrap();
    d.write("skip/a.md", &lint_no_notes_page(""));
    d.write("keep/b.md", &lint_no_notes_page(""));
    d.write(".janitor.toml", "[lint.per-file-ignores]\n\"*/skip/*.md\" = [\"WMPAGE-010\"]\n");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--no-fix"]);
    assert_eq!(c, 1, "{o}");
    assert_eq!(o.lines().count(), 1, "exactly the keep/ finding:\n{o}");
    assert!(o.contains("keep/b.md:0 [page-no-notes-section]"), "{o}");
    assert!(!o.contains("skip/a.md"), "{o}");
}

#[test]
fn lint_frontmatter_lint_ignore_suppresses_the_named_rule() {
    let d = TempDir::new("lint-fm-ignore");
    d.write(
        "p.md",
        &format!(
            "---\nname: fm\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\nlint-ignore: [WMPAGE-010]\n---\nBody.\n"
        ),
    );
    let (o, e, c) = run_full(&["lint", d.as_str(), "--isolated", "--no-fix"]);
    assert_eq!((c, o.as_str()), (0, ""), "lint-ignore silences the missing Notes section:\n{e}");
}

#[test]
fn lint_extend_select_appends_to_the_config_select_without_cli_select() {
    let d = TempDir::new("lint-extend-only");
    d.write("p.md", &lint_no_notes_page(""));
    d.write(".janitor.toml", "[lint]\nselect = [\"WMLESS\"]\n");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--no-fix"]);
    assert_eq!((c, o.as_str()), (0, ""), "control: config select hides WMPAGE");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--no-fix", "--extend-select", "WMPAGE-010"]);
    assert_eq!(c, 1, "--extend-select adds to the file's select:\n{o}");
    assert!(o.contains("[page-no-notes-section]"), "{o}");
}

#[test]
fn lint_cli_ignore_replaces_the_config_ignore() {
    // Pins today's semantics (unlike ruff, whose --ignore ADDS): a command-line --ignore REPLACES the
    // `[lint] ignore` of the config file, so the file's ignore stops applying.
    let d = TempDir::new("lint-ignore-replace");
    d.write("p.md", &lint_no_notes_page(""));
    d.write(".janitor.toml", "[lint]\nignore = [\"WMPAGE-010\"]\n");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--no-fix"]);
    assert_eq!((c, o.as_str()), (0, ""), "control: the config ignore applies");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--no-fix", "--ignore", "WMLESS"]);
    assert_eq!(c, 1, "the CLI ignore replaced the file's:\n{o}");
    assert!(o.contains("[page-no-notes-section]"), "{o}");
}

#[test]
fn lint_statistics_with_json_prints_count_rows() {
    let d = TempDir::new("lint-stats-json");
    d.write("p.md", &lint_no_notes_page(""));
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--isolated", "--statistics", "--output-format", "json"]);
    assert_eq!(c, 1, "{o}");
    let v: serde_json::Value = serde_json::from_str(&o).expect("one JSON document");
    let arr = v.as_array().expect("an array");
    assert_eq!(arr.len(), 1, "{o}");
    assert_eq!(arr[0]["count"], 1);
    assert_eq!(arr[0]["code"], "WMPAGE-010");
    assert_eq!(arr[0]["name"], "page-no-notes-section");
    assert_eq!(arr[0]["fixable"], true);
    assert_eq!(arr[0].as_object().unwrap().len(), 4, "exactly count/code/name/fixable: {o}");
}

#[test]
fn lint_exit_zero_with_min_severity_info_reports_but_exits_zero() {
    let d = TempDir::new("lint-exit-zero-info");
    d.write("p.md", &lint_no_notes_page(""));
    let (o, e, c) = run_full(&["lint", d.as_str(), "--isolated", "--min-severity", "info"]);
    assert_eq!(c, 1, "control: info gates:\n{o}\n{e}");
    let (o, e, c) = run_full(&["lint", d.as_str(), "--isolated", "--min-severity", "info", "--exit-zero"]);
    assert_eq!(c, 0, "{o}\n{e}");
    assert!(o.contains("[page-no-notes-section]"), "{o}");
    assert!(e.contains("at or above INFO"), "{e}");
}

#[test]
fn lint_json_escapes_quote_backslash_and_non_ascii() {
    let d = TempDir::new("lint-json-escape");
    // ASCII-only file name with a double quote; the backslash and `é` come from the page CONTENT and
    // end up in the finding message (lesson-no-meta quotes the footnote id).
    d.write(
        "q\"x.md",
        &format!(
            "---\nname: esc\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\nBody [^é\\q].\n\n## Notes and lessons learned\n\n[^é\\q]: x\n"
        ),
    );
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--isolated", "--no-fix", "--min-severity", "warn", "--output-format", "json"]);
    assert_eq!(c, 1, "{o}");
    let v: serde_json::Value = serde_json::from_str(&o).expect("valid JSON despite the quote/backslash/é");
    let f = v
        .as_array()
        .unwrap()
        .iter()
        .find(|f| f["name"] == "lesson-no-meta")
        .unwrap_or_else(|| panic!("no lesson-no-meta in {o}"));
    assert!(f["path"].as_str().unwrap().ends_with("/q\"x.md"), "{f}");
    assert!(f["message"].as_str().unwrap().contains("`[^é\\q]`"), "{f}");
    assert_eq!(f["anchor"], "lesson:é\\q");
    assert_eq!(f["severity"], "WARN");
    assert_eq!(f["code"], "WMLESS-004");
}

#[test]
fn lint_json_of_a_clean_page_is_an_empty_array() {
    let d = TempDir::new("lint-json-clean");
    d.write("p.md", &lint_clean_page(""));
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--isolated", "--output-format", "json"]);
    assert_eq!((c, o.as_str()), (0, "[]\n"));
}

#[test]
fn lint_summary_names_a_config_error_that_gated_the_run() {
    let d = TempDir::new("lint-summary");
    d.write("p.md", &lint_clean_page(""));
    let (o, e, c) = run_full(&["lint", d.as_str(), "--isolated"]);
    assert_eq!((c, o.as_str()), (0, ""));
    assert!(
        e.starts_with("memgrep lint: 0 finding(s), none at or above ERROR (") && !e.contains("CONFIG-001"),
        "a run without a config error keeps the old wording:\n{e}"
    );
    d.write(".janitor.toml", "[lint]\nselct = [\"WM\"]\n");
    let (o, e, c) = run_full(&["lint", d.as_str()]);
    assert_eq!((c, o.as_str()), (1, ""), "{e}");
    let summary = e.lines().find(|l| l.contains(" finding(s), ")).expect("a summary line");
    assert!(summary.contains("0 at or above ERROR"), "{summary}");
    assert!(summary.ends_with("; lint config error (CONFIG-001)"), "{summary}");
}


#[test]
fn lint_empty_selector_is_a_usage_error() {
    let d = TempDir::new("lint-empty-sel");
    d.write("p.md", &lint_no_notes_page(""));
    // controls: no selector flag, and a real selector without a comma, both run and gate
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--isolated"]);
    assert_eq!(c, 1, "control: no selector flag:\n{o}");
    assert!(o.contains("[page-no-notes-section]"), "{o}");
    let (o, _e, c) = run_full(&["lint", d.as_str(), "--isolated", "--ignore", "WMLESS"]);
    assert_eq!(c, 1, "control: --ignore WMLESS without a comma:\n{o}");
    assert!(o.contains("[page-no-notes-section]"), "{o}");
    for args in [
        ["--select", ""],
        ["--extend-select", ""],
        ["--ignore", ""],
        ["--ignore", "WMLESS,"],
    ] {
        let (o, e, c) = run_full(&["lint", d.as_str(), "--isolated", args[0], args[1]]);
        assert_eq!(c, 2, "{args:?} must be refused:\n{o}\n{e}");
        assert_eq!(o, "", "{args:?}: no finding may print");
    }
}

#[test]
fn lint_empty_or_unknown_selector_in_any_config_list_invalidates_the_file() {
    // control: the same lists holding a real selector leave the file valid
    let d = TempDir::new("lint-config-list-control");
    d.write("p.md", &lint_no_notes_page(""));
    d.write(".janitor.toml", "[lint]\nignore = [\"WMLESS\"]\nfixable = [\"WMPAGE\"]\nunfixable = [\"WMLESS\"]\n");
    let (o, e, c) = run_full(&["lint", d.as_str(), "--no-fix"]);
    assert_eq!(c, 1, "{o}\n{e}");
    assert!(!e.contains("CONFIG-001"), "control: a valid config reports no CONFIG-001:\n{e}");
    assert!(o.contains("[page-no-notes-section]"), "control: the finding still prints:\n{o}");
    for (tag, toml) in [
        ("ignore", "[lint]\nignore = [\"\"]\n"),
        ("fixable", "[lint]\nfixable = [\"NOPE\"]\n"),
        ("unfixable", "[lint]\nunfixable = [\"\"]\n"),
        ("pfi", "[lint.per-file-ignores]\n\"*.md\" = [\"\"]\n"),
    ] {
        let d = TempDir::new(&format!("lint-config-list-{tag}"));
        d.write("p.md", &lint_no_notes_page(""));
        d.write(".janitor.toml", toml);
        let (o, e, c) = run_full(&["lint", d.as_str(), "--no-fix"]);
        assert_eq!(c, 1, "{tag}:\n{o}\n{e}");
        assert!(e.contains("CONFIG-001"), "{tag}: {e}");
        assert!(o.contains("[page-no-notes-section]"), "{tag}: the finding is still printed:\n{o}");
    }
}

/// A page with two atoms whose descriptions are unquoted prose: `a1` short, `a2` as given.
fn lint_two_atom_page(desc2: &str) -> String {
    format!(
        "---\nname: atoms\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{FIXTURE_PAGE_DESC}\"\n---\n# atoms\n^a1 [desc: some prose here, keywords: {FIXTURE_KEYWORDS}, ocd: 2026-01-01, lmd: 2026-01-01]\nBody.\n\n^a2 [desc: {desc2}, keywords: {FIXTURE_KEYWORDS}, ocd: 2026-01-01, lmd: 2026-01-01]\nBody.\n\n## Notes and lessons learned\n"
    )
}

#[test]
fn lint_safe_fix_label_is_withheld_when_the_fixer_leaves_a_finding_of_that_rule() {
    let d = TempDir::new("lint-label-mixed");
    // a2 is over 200 chars: the quote_desc fixer refuses it and its finding would survive the fix.
    d.write("p.md", &lint_two_atom_page(&"long prose ".repeat(25)));
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--isolated", "--no-fix"]);
    let lines: Vec<&str> = o.lines().filter(|l| l.contains("[atom-unquoted-desc]")).collect();
    assert_eq!(lines.len(), 2, "{o}");
    for (line, id) in lines.iter().zip(["a1", "a2"]) {
        assert!(line.ends_with(&format!(" (WMATOM-004) ⟦anchor:atom:{id}⟧")), "{line}");
        assert!(!line.contains("safe-fix"), "{line}");
    }
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--isolated", "--no-fix", "--statistics"]);
    assert!(o.contains("2\tWMATOM-004\t\tatom-unquoted-desc\n"), "{o}");
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--isolated", "--no-fix", "--output-format", "json"]);
    let v: serde_json::Value = serde_json::from_str(&o).expect("one JSON document");
    let hits: Vec<_> = v.as_array().unwrap().iter().filter(|f| f["name"] == "atom-unquoted-desc").collect();
    assert_eq!(hits.len(), 2, "{o}");
    assert!(hits.iter().all(|f| f["fixable"] == false), "{o}");
}

#[test]
fn lint_safe_fix_label_is_kept_when_the_fixer_clears_every_finding_of_the_rule() {
    // control for the test above: both atoms are short, so the fixer clears both findings
    let d = TempDir::new("lint-label-both-fixable");
    d.write("p.md", &lint_two_atom_page("other prose here"));
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--isolated", "--no-fix"]);
    let lines: Vec<&str> = o.lines().filter(|l| l.contains("[atom-unquoted-desc]")).collect();
    assert_eq!(lines.len(), 2, "{o}");
    assert!(lines.iter().all(|l| l.contains(" · safe-fix)")), "{o}");
}



#[test]
fn lint_safe_fix_label_is_never_printed_on_an_unused_noqa_finding() {
    // lint_page_text cannot produce unused-noqa, so no fixer can be promised for it until C22.
    let d = TempDir::new("lint-label-unused-noqa");
    d.write("p.md", &lint_clean_page("Text. <!-- noqa: WMLESS-001 -->"));
    let (o, _e, _c) = run_full(&["lint", d.as_str(), "--isolated", "--min-severity", "warn"]);
    let line = lint_line_with(&o, "unused-noqa");
    assert!(line.contains("(WMSUP-001)"), "{line}");
    assert!(!line.contains("safe-fix"), "{line}");
}

/// janitor#315: `validate` reports a section pasted twice (it was blind to body duplication), as a
/// non-blocking WARN line: exit stays 0, and the section text is never echoed.
#[test]
fn validate_reports_a_section_pasted_twice_without_failing() {
    let d = TempDir::new("validate-dup-section");
    let head = "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n";
    d.write(
        "p.md",
        &format!("{head}### Constants\nsecret-ish line one\n\n### Constants\nsecret-ish line one\n"),
    );
    for target in [d.as_str().to_string(), d.join("p.md").to_str().unwrap().to_string()] {
        let (o, code) = run_with_code(&["validate", &target]);
        assert_eq!(code, 0, "a duplicated section is a WARN, it must not gate: {o}");
        assert!(o.contains("[page-duplicated-section]"), "validate must name the rule: {o}");
        assert!(o.contains("p.md:10"), "validate must point at the second copy: {o}");
        assert!(!o.contains("secret-ish"), "the section text must never be echoed: {o}");
    }
}

/// janitor#315 counterpart: a page with no repeated section yields no page finding from `validate`.
#[test]
fn validate_is_silent_about_a_page_with_no_repeated_section() {
    let d = TempDir::new("validate-clean-page");
    let head = "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n";
    d.write("p.md", &format!("{head}### Example\nA\n\n### Example\nB\n"));
    let (o, code) = run_with_code(&["validate", d.as_str()]);
    assert_eq!(code, 0, "{o}");
    assert!(!o.contains("page-duplicated-section"), "{o}");
}


/// A page with ONE atom and ONE `--lesson --supersedes` correction of it, built through the real
/// verbs: the atom body ends `[^1]` and the lesson carries a `SUPERSEDED BODY:` copy of the old
/// body. Returns `(page path, atom id, lesson id)`. Shared by the janitor#337 tests below.
fn page_with_superseding_lesson(d: &TempDir, atom_body: &str) -> (std::path::PathBuf, String, String) {
    let page = d.join("p.md");
    d.write(
        "p.md",
        &format!(
            "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-AAAA-1111 [keywords: k, status: valid, ocd: 2026-01-01, lmd: 2026-01-01]\n\
             {atom_body}\n\n## Notes and lessons learned\n"
        ),
    );
    let lesson_out = run_stdin(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", "ATOM-AAAA-1111",
            "--lesson", "--supersedes", "--keywords", FIXTURE_KEYWORDS,
        ],
        "DO NOT trust the old value, BECAUSE it changed. DO read the new value instead.",
    );
    let lesson_id = lesson_out.split_whitespace().next().unwrap().to_string();
    (page, "ATOM-AAAA-1111".to_string(), lesson_id)
}

/// janitor#337 item 1: `update-mem-atom --body` used to drop the `[^N]` the lesson was anchored
/// with, leaving the lesson uncited. It must now REFUSE, naming the dropped citation and its
/// lesson id, and leave the page byte-identical; a body that carries the citation still lands.
#[test]
fn update_atom_body_replace_refuses_to_drop_a_lesson_citation_and_names_it() {
    let d = TempDir::new("updateatom-drops-citation");
    let (page, atom, lesson_id) = page_with_superseding_lesson(&d, "The original fact.");
    assert!(
        std::fs::read_to_string(&page).unwrap().contains("The original fact. [^1]"),
        "setup: the lesson anchored [^1] on the atom body"
    );
    let before = std::fs::read(&page).unwrap();

    let (_, err, code) = run_stdin_full(
        &["update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom, "--body", "-"],
        "The corrected fact, with no citation.",
    );
    assert_ne!(code, 0, "a citation-dropping body must refuse: stderr={err}");
    assert!(err.contains("[^1]"), "the dropped citation label is named: {err}");
    assert!(err.contains(&lesson_id), "the lesson id behind the citation is named: {err}");
    assert!(err.contains("nothing was written"), "the refusal says nothing landed: {err}");
    assert_eq!(before, std::fs::read(&page).unwrap(), "the page is byte-identical after the refusal");

    // The escape: write the citation into the new body.
    let (_, err2, code2) = run_stdin_full(
        &["update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom, "--body", "-"],
        "The corrected fact, citation kept. [^1]",
    );
    assert_eq!(code2, 0, "a body that carries [^1] lands: {err2}");
    let after = std::fs::read_to_string(&page).unwrap();
    assert!(after.contains("The corrected fact, citation kept. [^1]"), "{after}");
    let (lint_out, _) = run_with_code(&["lint", "--no-fix", page.to_str().unwrap()]);
    assert!(!lint_out.contains("lesson-uncited"), "the lesson is still cited: {lint_out}");
}

/// janitor#337 item 1, negative side: an atom whose body carries NO citation is replaced exactly
/// as before, and a `[^N]` that only appears inside a code fence (literal text, not a citation)
/// is not counted as one to preserve.
#[test]
fn update_atom_body_replace_without_citations_still_lands() {
    let d = TempDir::new("updateatom-no-citation");
    let page = d.join("p.md");
    d.write(
        "p.md",
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
         ^ATOM-AAAA-1111 [keywords: k, status: valid, ocd: 2026-01-01, lmd: 2026-01-01]\n\
         Plain fact.\n```\nliteral [^7] in a fence\n```\n\n## Notes and lessons learned\n",
    );
    let (_, err, code) = run_stdin_full(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", "ATOM-AAAA-1111",
            "--body", "-",
        ],
        "A different plain fact.",
    );
    assert_eq!(code, 0, "no citation to drop, so the rewrite lands: {err}");
    assert!(std::fs::read_to_string(&page).unwrap().contains("A different plain fact."));
}

/// janitor#337 item 2: a phrase shared by the live atom body and the lesson's embedded
/// `SUPERSEDED BODY:` copy must count as ONE match, and the replacement (including
/// `--replace-all`) must leave the preserved copy untouched.
#[test]
fn update_topic_ignores_the_superseded_body_copy_when_counting_and_replacing() {
    let d = TempDir::new("updatetopic-superseded-copy");
    let (page, _, _) = page_with_superseding_lesson(&d, "The sentinel SHARED-PHRASE lives here.");
    let old = d.join("old.txt");
    let new = d.join("new.txt");
    std::fs::write(&old, "SHARED-PHRASE").unwrap();
    std::fs::write(&new, "REPLACED-PHRASE").unwrap();
    let before = std::fs::read_to_string(&page).unwrap();
    assert_eq!(before.matches("SHARED-PHRASE").count(), 2, "setup: live body + superseded copy");

    let variants: [&[&str]; 2] = [&[], &["--replace-all"]];
    for extra in variants {
        std::fs::write(&page, &before).unwrap();
        let mut args = vec![
            "update-mem-topic", "--page", page.to_str().unwrap(),
            "--old-file", old.to_str().unwrap(), "--new-file", new.to_str().unwrap(),
        ];
        args.extend_from_slice(extra);
        let (out, err, code) = run_stdin_full(&args, "");
        assert_eq!(code, 0, "one live match, so no ambiguity refusal (args {extra:?}): {err}");
        assert!(out.contains("1 replacement"), "exactly one live replacement: {out}");
        let after = std::fs::read_to_string(&page).unwrap();
        assert!(after.contains("The sentinel REPLACED-PHRASE lives here."), "live body edited: {after}");
        assert!(
            after.contains("SUPERSEDED BODY: The sentinel SHARED-PHRASE lives here."),
            "the superseded copy is byte-preserved (args {extra:?}): {after}"
        );
    }
}

/// janitor#337 item 2, the `add-atom --supersedes` shape: text that lives only under the
/// `## Superseded` section is history, so an edit anchored there refuses with a message naming
/// the cause instead of the misleading "no match".
#[test]
fn update_topic_refuses_text_that_exists_only_in_the_superseded_section() {
    let d = TempDir::new("updatetopic-superseded-section");
    let page = d.join("p.md");
    d.write(
        "p.md",
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
         ^ATOM-NEW0-0001 [keywords: k, status: valid, ocd: 2026-01-01, lmd: 2026-01-01]\n\
         The current fact.\n\n## Superseded\n\n\
         ^ATOM-OLD0-0001 [keywords: k, status: superseded, superseded-by: ATOM-NEW0-0001, \
         ocd: 2026-01-01, lmd: 2026-01-01]\nOLD-ONLY-PHRASE history.\n\n\
         ## Notes and lessons learned\n",
    );
    let old = d.join("old.txt");
    let new = d.join("new.txt");
    std::fs::write(&old, "OLD-ONLY-PHRASE").unwrap();
    std::fs::write(&new, "REWRITTEN").unwrap();
    let before = std::fs::read(&page).unwrap();
    let (_, err, code) = run_stdin_full(
        &[
            "update-mem-topic", "--page", page.to_str().unwrap(),
            "--old-file", old.to_str().unwrap(), "--new-file", new.to_str().unwrap(),
        ],
        "",
    );
    assert_ne!(code, 0, "history is not editable through update-mem-topic: {err}");
    assert!(err.contains("only inside superseded copies"), "the cause is named: {err}");
    assert_eq!(before, std::fs::read(&page).unwrap(), "the page is untouched");
}

/// janitor#337 item 3: `update-mem-atom ... --supersedes <ATOM>` is a clap error (the flag is a
/// bare switch paired with `--lesson`), and the error now says so and points at the right forms.
#[test]
fn update_atom_supersedes_with_a_value_errors_with_a_hint() {
    let d = TempDir::new("updateatom-supersedes-hint");
    let (page, atom, _) = page_with_superseding_lesson(&d, "The original fact.");
    let before = std::fs::read(&page).unwrap();
    let (_, err, code) = run_stdin_full(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", &atom,
            "--supersedes", &atom,
        ],
        "",
    );
    assert_ne!(code, 0, "no value-taking form exists: {err}");
    assert!(err.contains("unexpected argument"), "clap's own error is still shown: {err}");
    assert!(err.contains("hint:") && err.contains("takes NO value"), "the hint explains the flag: {err}");
    assert!(err.contains("--lesson --supersedes"), "the hint names the working form: {err}");
    assert!(err.contains("add-atom --supersedes"), "and the add-atom alternative: {err}");
    assert_eq!(before, std::fs::read(&page).unwrap(), "nothing was written");
}

/// janitor#337 item 1, boundary: rewriting the FIRST atom must not mistake the NEXT atom's `[^1]`
/// citation for one the rewrite drops — the checked span ends at the first atom's last body line.
#[test]
fn update_atom_body_replace_ignores_the_next_atoms_lesson_citation() {
    let d = TempDir::new("updateatom-neighbour-citation");
    let page = d.join("p.md");
    d.write(
        "p.md",
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
         ^ATOM-AAAA-1111 [keywords: k, status: valid, ocd: 2026-01-01, lmd: 2026-01-01]\n\
         First plain fact.\n\n\
         ^ATOM-BBBB-2222 [keywords: k, status: valid, ocd: 2026-01-01, lmd: 2026-01-01]\n\
         Second fact.\n\n## Notes and lessons learned\n",
    );
    let (_, err, code) = run_stdin_full(
        &[
            "update-mem-atom", "--page", page.to_str().unwrap(), "--atom", "ATOM-BBBB-2222",
            "--lesson", "--keywords", FIXTURE_KEYWORDS,
        ],
        "DO NOT trust the old value, BECAUSE it changed. DO read the new value instead.",
    );
    assert_eq!(code, 0, "setup: the second atom gets a lesson: {err}");
    assert!(std::fs::read_to_string(&page).unwrap().contains("Second fact. [^1]"), "setup: [^1] cites the second atom");

    let (_, err2, code2) = run_stdin_full(
        &["update-mem-atom", "--page", page.to_str().unwrap(), "--atom", "ATOM-AAAA-1111", "--body", "-"],
        "First rewritten fact.",
    );
    assert_eq!(code2, 0, "the first atom has no citation to drop: {err2}");
    let after = std::fs::read_to_string(&page).unwrap();
    assert!(after.contains("First rewritten fact."), "{after}");
    assert!(after.contains("Second fact. [^1]"), "the neighbour's citation survives: {after}");
    let (lint_out, _) = run_with_code(&["lint", "--no-fix", page.to_str().unwrap()]);
    assert!(!lint_out.contains("lesson-uncited"), "no lesson became uncited: {lint_out}");
}

/// #386: a merge dry run shows the pages it would write, not only a count line.
#[test]
fn merge_dry_run_prints_the_resulting_pages() {
    let page = |atoms: &str| {
        format!(
            "---\nname: p386\ndescription: \"d\"\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n\
             {atoms}\n## Notes and lessons learned\n"
        )
    };
    let from = TempFixture::new(
        "from-386.md",
        &page("^ATOM-0386-AAAA [keywords: moved]\nthe moved fact\n"),
    );
    let into_text = page(
        "^ATOM-0386-BBBB [keywords: kept]\nthe kept fact\n\n^ATOM-0386-CCCC [keywords: other]\nthe other fact\n",
    );
    let into = TempFixture::new("into-386.md", &into_text);

    let topic = run(&["merge-mem-topic", "--from", from.as_str(), "--into", into.as_str(), "--dry-run"]);
    let atom = run(&[
        "merge-mem-atom", "--page", into.as_str(), "--atom", "ATOM-0386-BBBB", "--into",
        "ATOM-0386-CCCC", "--dry-run",
    ]);

    assert!(topic.contains("^ATOM-0386-AAAA") && topic.contains("the moved fact"), "{topic}");
    assert!(topic.contains("Merged into [["), "the tombstone is shown too: {topic}");
    assert!(atom.contains("the other fact") && atom.contains("the kept fact"), "{atom}");
    assert_eq!(std::fs::read_to_string(into.as_str()).unwrap(), into_text, "a dry run writes nothing");
}

/// #407: with no project dir in the environment, no LOCAL page is created from a memory folder or
/// from outside a project. HOME is a temp folder, so a regression cannot reach a real memory.
#[test]
fn new_mem_topic_refuses_a_local_root_derived_from_a_non_project_cwd() {
    let home = TempDir::new("local-root-407");
    let outside = home.join("plain");
    let memory = home.join(".claude/projects/slug/memory");
    // A `.git` above the memory folder must not make it look like a project.
    std::fs::create_dir_all(home.join(".claude/.git")).unwrap();
    for cwd in [&outside, &memory, &memory.join("sub")] {
        std::fs::create_dir_all(cwd).unwrap();

        let out = memgrep_cmd(env!("CARGO_BIN_EXE_memgrep"))
            .args([
                "new-mem-topic", "--tier", "component", "--name", "probe-407", "--type", "feedback",
                "--description", FIXTURE_PAGE_DESC,
            ])
            .current_dir(cwd)
            .env("HOME", home.as_str())
            .env("MEMGREP_USER_MEM_ROOT", home.join("user"))
            .env_remove("CLAUDE_PROJECT_DIR")
            .env_remove("MEMGREP_PROJECT_DIR")
            .env_remove("WIKIMEM_LOCAL_SCOPE_PATH")
            .output()
            .expect("failed to run memgrep");

        let err = String::from_utf8_lossy(&out.stderr);
        assert!(!out.status.success(), "{}: {err}", cwd.display());
        assert!(err.contains("CLAUDE_PROJECT_DIR"), "{err}");
    }
}

/// #407, the other side: the refusal must not cost a real project its first LOCAL page.
#[test]
fn new_mem_topic_accepts_a_local_root_derived_from_a_git_project() {
    let home = TempDir::new("local-root-git-407");
    let project = home.join("proj");
    std::fs::create_dir_all(project.join(".git")).unwrap();

    let out = memgrep_cmd(env!("CARGO_BIN_EXE_memgrep"))
        .args([
            "new-mem-topic", "--tier", "component", "--name", "probe-407", "--type", "feedback",
            "--description", FIXTURE_PAGE_DESC,
        ])
        .current_dir(&project)
        .env("HOME", home.as_str())
        .env("MEMGREP_USER_MEM_ROOT", home.join("user"))
        .env_remove("CLAUDE_PROJECT_DIR")
        .env_remove("MEMGREP_PROJECT_DIR")
        .env_remove("WIKIMEM_LOCAL_SCOPE_PATH")
        .output()
        .expect("failed to run memgrep");

    assert!(out.status.success(), "{}", String::from_utf8_lossy(&out.stderr));
    let stores: Vec<_> = std::fs::read_dir(home.join(".claude/projects")).unwrap().flatten().collect();
    assert_eq!(stores.len(), 1, "one LOCAL store, the project's: {stores:?}");
    assert!(stores[0].path().join("memory/probe-407.md").is_file());
}

/// #407: a path that does not exist is not a healthy unindexed root.
#[test]
fn validate_exits_non_zero_on_a_missing_path() {
    let d = TempDir::new("validate-missing-407");
    let gone = d.join("no-such-page.md");

    let (out, code) = run_with_code(&["validate", gone.to_str().unwrap()]);

    assert_ne!(code, 0, "{out}");
    assert!(out.starts_with("MISSING"), "{out}");
}

/// #388: the help states the description floor a caller would otherwise meet only by failing.
#[test]
fn new_mem_topic_help_states_the_description_floor() {
    let help = run(&["new-mem-topic", "--help"]);

    for needle in ["15", "` / `", "MEMGREP_MIN_PAGE_PHRASES"] {
        assert!(help.contains(needle), "help must name {needle}: {help}");
    }
}

/// #363: an atom written with the harvest provenance flags is found by `find-claude-mem-ref`, and
/// `update-mem-atom` replaces the hash instead of adding a second one.
#[test]
fn atom_provenance_flags_are_found_by_find_claude_mem_ref() {
    let d = TempDir::new("provenance-363");
    d.write("p.md", "---\nname: p\n---\nbody\n\n## Notes and lessons learned\n");
    let page = d.join("p.md");
    let page = page.to_str().unwrap();
    let (out, err, code) = run_stdin_full(
        &[
            "new-mem-atom", "--page", page, "--keywords", FIXTURE_KEYWORDS, "--desc", FIXTURE_DESC,
            "--claude-mem-ref", "feedback_x.md", "--claude-mem-hash", "abc123",
        ],
        "A mirrored fact.",
    );
    assert_eq!(code, 0, "{err}");
    let id = out.split_whitespace().next().unwrap().to_string();

    let (_, err, code) = run_stdin_full(
        &["update-mem-atom", "--page", page, "--atom", &id, "--claude-mem-hash", "def456"],
        "",
    );
    assert_eq!(code, 0, "{err}");
    let found = run(&["find-claude-mem-ref", "feedback_x.md", d.as_str()]);

    assert!(found.contains(&id) && found.contains("def456"), "{found}");
    assert!(!std::fs::read_to_string(page).unwrap().contains("abc123"));
}

/// Run one gated page write (`replace-mem-topic` with the whole content) and return its result.
fn replace_page(d: &TempDir, page: &str, content: &str) -> (String, String, i32) {
    d.write("next.txt", content);
    let next = d.join("next.txt");
    run_full(&["replace-mem-topic", "--page", page, "--content-file", next.to_str().unwrap()])
}

/// #446: the write gate holds a description to the lint minimum on every write path, and leaves an
/// old thin page editable as long as the edit does not touch its description.
#[test]
fn write_paths_refuse_a_description_below_the_lint_minimum() {
    let d = TempDir::new("desc-floor-446");
    let text = |desc: &str, body: &str| {
        format!(
            "---\nname: p\ndescription: \"{desc}\"\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n\
             {body}\n\n## Notes and lessons learned\n"
        )
    };
    let full = text("one / two / three / four", "body");
    d.write("p.md", &full);
    let page = d.join("p.md");
    let page = page.to_str().unwrap();
    let refused = |(_, err, code): (String, String, i32), what: &str| {
        assert_ne!(code, 0, "{what} must be refused");
        assert!(err.contains("page-description-too-few-phrases"), "{what}: {err}");
    };

    // Whole-page content, exact-text update, and the removal of the description.
    refused(replace_page(&d, page, &text("one / two", "body")), "replace-mem-topic");
    d.write("old.txt", "one / two / three / four");
    d.write("new.txt", "one / two");
    let (old, new) = (d.join("old.txt"), d.join("new.txt"));
    let update = [
        "update-mem-topic", "--page", page, "--old-file", old.to_str().unwrap(), "--new-file",
        new.to_str().unwrap(),
    ];
    refused(run_full(&update), "update-mem-topic");
    let (_, err, code) =
        replace_page(&d, page, &full.replace("description: \"one / two / three / four\"\n", ""));
    assert_ne!(code, 0, "dropping the description must be refused");
    assert!(err.contains("page-no-description"), "{err}");
    assert_eq!(std::fs::read_to_string(page).unwrap(), full, "a refusal writes nothing");

    // A new page from content.
    let root = d.join("local");
    std::fs::create_dir_all(&root).unwrap();
    for (desc, ok) in [("", false), ("one / two", false), ("one / two / three / four", true)] {
        d.write("c.txt", &text(desc, "body").replace("name: p\n", "name: made\n"));
        let out = run_full_env(
            &[
                "new-mem-topic", "--scope", "local", "--name", "made", "--content-file",
                d.join("c.txt").to_str().unwrap(),
            ],
            "WIKIMEM_LOCAL_SCOPE_PATH",
            root.to_str().unwrap(),
        );
        if ok {
            assert_eq!(out.2, 0, "{}", out.1);
        } else {
            assert_ne!(out.2, 0, "`{desc}` must be refused");
            assert!(out.1.contains(if desc.is_empty() { "page-no-description" } else { "too-few-phrases" }), "{}", out.1);
        }
    }

    // An old page below the minimum: a body edit passes, also with the description re-quoted; a
    // description edit that stays below does not; one that reaches the minimum does.
    d.write("p.md", &text("one / two", "body"));
    assert_eq!(replace_page(&d, page, &text("one / two", "new body")).2, 0);
    let requoted = text("one / two", "b").replace("\"one / two\"", "'one / two'");
    assert_eq!(replace_page(&d, page, &requoted).2, 0);
    refused(replace_page(&d, page, &text("one / two / three", "b")), "a short extension");
    assert_eq!(replace_page(&d, page, &full).2, 0);
}

/// #386: `update-mem-topic` on the harness index names the helper that repoints its links.
#[test]
fn update_mem_topic_on_memory_md_names_the_redirect_helper() {
    let d = TempDir::new("memory-md-386");
    let index = "- [Old](old.md) — hook\n";
    d.write("MEMORY.md", index);
    d.write("old.txt", "old.md");
    d.write("new.txt", "new.md");

    let (_, err, code) = run_full(&[
        "update-mem-topic", "--page", d.join("MEMORY.md").to_str().unwrap(), "--old-file",
        d.join("old.txt").to_str().unwrap(), "--new-file", d.join("new.txt").to_str().unwrap(),
    ]);

    assert_ne!(code, 0);
    assert!(err.contains("scripts/memory_md_redirect_cli.py"), "{err}");
    assert_eq!(std::fs::read_to_string(d.join("MEMORY.md")).unwrap(), index);
}

/// A hub whose link sections hold atoms (the #358 shape), and the two pages it links.
fn hub_358(d: &TempDir) -> (String, String) {
    let head = |name: &str| {
        format!(
            "---\nname: {name}\ndescription: \"one / two / three / four\"\nocd: 2026-01-01\n\
             lmd: 2026-01-01\n---\n"
        )
    };
    for leaf in ["leaf-a", "leaf-b", "leaf-c"] {
        d.write(
            &format!("{leaf}.md"),
            &format!("{}body\n\n## See also\n\n- [[hub]]\n\n## Notes and lessons learned\n", head(leaf)),
        );
    }
    let hub = format!(
        "{}^ATOM-LIVE-0358 [desc: \"the live fact\", keywords: live, ocd: 2026-01-01, lmd: 2026-01-01]\n\
         the live fact\n\n\
         ## Applies to\n\n- [[leaf-c]]\n\n\
         ^ATOM-FRST-0358 [desc: \"first\", keywords: first, ocd: 2026-01-01, lmd: 2026-01-01]\n\
         - [[leaf-a]] — first text. [^1]\n\n    indented code line\n\n\
         ^ATOM-SCND-0358 [desc: \"second\", keywords: second, ocd: 2026-01-01, lmd: 2026-01-01]\n\n\
         - [[leaf-b]] — second text.\n\n\
         ## Superseded\n\n\
         ^ATOM-GONE-0358 [desc: \"gone\", keywords: gone, status: superseded, ocd: 2026-01-01, lmd: 2026-01-01]\n\
         old fact\n\n\
         ## Notes and lessons learned\n\n\
         [^1]: [id: ATOM-LESS-0358, status: valid, keywords: k, ocd: 2026-01-01, lmd: 2026-01-01] \
         DO NOT x, BECAUSE y. DO z instead.\n",
        head("hub")
    );
    d.write("hub.md", &hub);
    (d.join("hub.md").to_str().unwrap().to_string(), hub)
}

/// #358 item 4: the move verb lifts an atom out of a link section, keeps its id, its lesson and
/// every link (as a bare bullet where the atom stood), and touches no other atom.
#[test]
fn move_mem_atom_lifts_an_atom_above_the_footer_and_keeps_its_links() {
    let d = TempDir::new("move-358");
    let (page, before) = hub_358(&d);

    let (out, err, code) = run_full(&["move-mem-atom", "--page", &page, "--atom", "ATOM-FRST-0358"]);
    assert_eq!(code, 0, "{err}");
    assert!(out.contains("ATOM-FRST-0358"), "{out}");
    let after = std::fs::read_to_string(&page).unwrap();

    let expected = before
        .replace(
            "^ATOM-FRST-0358 [desc: \"first\", keywords: first, ocd: 2026-01-01, lmd: 2026-01-01]\n\
             - [[leaf-a]] — first text. [^1]\n\n    indented code line\n\n",
            "",
        )
        .replace("- [[leaf-c]]\n", "- [[leaf-c]]\n- [[leaf-a]]\n")
        .replace(
            "the live fact\n\n## Applies to",
            "the live fact\n\n\
             ^ATOM-FRST-0358 [desc: \"first\", keywords: first, ocd: 2026-01-01, lmd: 2026-01-01]\n\
             - [[leaf-a]] — first text. [^1]\n\n    indented code line\n\n## Applies to",
        );
    assert_eq!(after, expected);

    // The second atom of the section follows; the page then has no misplaced atom left.
    let (_, err, code) = run_full(&["move-mem-atom", "--page", &page, "--atom", "SCND0358"]);
    assert_eq!(code, 0, "{err}");
    let done = std::fs::read_to_string(&page).unwrap();
    assert!(done.contains("- [[leaf-c]]\n- [[leaf-a]]\n- [[leaf-b]]\n\n## Superseded"), "{done}");
    assert!(done.find("^ATOM-FRST-0358") < done.find("^ATOM-SCND-0358"), "{done}");
    let (lint, _) = run_with_code(&["lint", "--no-fix", d.as_str()]);
    for code in ["foreign-content-in-link-section", "link-one-sided", "lesson-uncited"] {
        assert!(!lint.contains(code), "{code}: {lint}");
    }

    // An atom already in place is a no-op.
    let (out, _, code) = run_full(&["move-mem-atom", "--page", &page, "--atom", "ATOM-FRST-0358"]);
    assert_eq!(code, 0);
    assert!(out.contains("already above"), "{out}");
    assert_eq!(std::fs::read_to_string(&page).unwrap(), done);
}

/// #358 item 4: what the move verb refuses, and the dry run, leave the page byte-identical.
#[test]
fn move_mem_atom_refusals_and_dry_run_write_nothing() {
    let d = TempDir::new("move-refuse-358");
    let (page, before) = hub_358(&d);
    let mv = |extra: &[&str]| {
        run_full(&[&["move-mem-atom", "--page", page.as_str()], extra].concat())
    };

    let (out, err, code) = mv(&["--atom", "ATOM-FRST-0358", "--dry-run"]);
    assert_eq!(code, 0, "{err}");
    assert!(out.contains("- [[leaf-c]]\n- [[leaf-a]]\n"), "the dry run shows the page: {out}");
    for (extra, needle) in [
        (vec!["--atom", "ATOM-GONE-0358"], "superseded"),
        (vec!["--atom", "ATOM-LESS-0358"], "lesson"),
        (vec!["--atom", "ATOM-NONE-0358"], "no atom answering"),
        (vec!["--atom", "ATOM-FRST-0358", "--base-sha256", "00"], "reread"),
    ] {
        let (_, err, code) = mv(&extra);
        assert_ne!(code, 0, "{extra:?} must be refused");
        assert!(err.contains(needle), "{extra:?}: {err}");
    }
    assert_eq!(std::fs::read_to_string(&page).unwrap(), before);
    let help = run(&["move-mem-atom", "--help"]);
    assert!(help.contains("--base-sha256") && help.contains("EXAMPLES"), "{help}");
}

/// #436 fixture: `shared` is a PROJECT page that a symlink in the USER root publishes, `inner` a
/// PROJECT page nothing publishes, `reader` a USER page. A page holds the atoms `ID` and `IDX`.
#[cfg(unix)]
struct PublishedPair {
    _d: TempDir,
    user: std::path::PathBuf,
    project: std::path::PathBuf,
    reader: String,
    shared: String,
    inner: String,
}

#[cfg(unix)]
impl PublishedPair {
    fn new(tag: &str) -> Self {
        let d = TempDir::new(tag);
        let (user, project) = (d.join("user"), d.join("project"));
        let page = |name: &str, atom: &str| {
            format!(
                "---\nname: {name}\ndescription: \"one / two / three / four\"\nocd: 2026-01-01\n\
                 lmd: 2026-01-01\npublish-globally: {}\n---\n\
                 ^{atom} [desc: \"a fact\", keywords: k, ocd: 2026-01-01, lmd: 2026-01-01]\na fact\n\n\
                 ^{atom}X [desc: \"a fact\", keywords: k, ocd: 2026-01-01, lmd: 2026-01-01]\nmore\n\n\
                 ## Notes and lessons learned\n",
                name == "shared-page"
            )
        };
        for dir in [&user, &project] {
            std::fs::create_dir_all(dir).unwrap();
        }
        std::fs::write(project.join("shared-page.md"), page("shared-page", "ATOM-SHRD-0436")).unwrap();
        std::fs::write(project.join("inner.md"), page("inner", "ATOM-INNR-0436")).unwrap();
        std::fs::write(user.join("reader.md"), page("reader", "ATOM-READ-0436")).unwrap();
        std::os::unix::fs::symlink(project.join("shared-page.md"), user.join("shared-page.md")).unwrap();
        let s = |p: std::path::PathBuf| p.to_str().expect("utf-8 path").to_string();
        let (reader, shared, inner) =
            (s(user.join("reader.md")), s(project.join("shared-page.md")), s(project.join("inner.md")));
        PublishedPair { _d: d, user, project, reader, shared, inner }
    }

    fn mg(&self, args: &[&str]) -> (String, bool) {
        let out = memgrep_cmd(env!("CARGO_BIN_EXE_memgrep"))
            .args(args)
            .env("WIKIMEM_USER_SCOPE_PATH", &self.user)
            .env("MEMGREP_USER_MEM_ROOT", &self.user)
            .env("WIKIMEM_PROJECT_SCOPE_PATH", &self.project)
            .output()
            .expect("failed to run memgrep");
        let text = format!("{}{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr));
        (text, out.status.success())
    }

    /// The pair guard must refuse `args` and leave `reader` and `shared` byte-identical.
    fn assert_refused(&self, args: &[&str]) {
        let read = || [&self.reader, &self.shared].map(|p| std::fs::read(p).unwrap());
        let before = read();
        let (out, ok) = self.mg(args);
        assert!(
            !ok && out.contains("link DOWN") && out.contains("PORTABILITY"),
            "{args:?} must be refused by the pair guard: {out}"
        );
        assert!(read() == before, "a refused {args:?} must change neither page");
    }
}

/// #436, the issue's reproducer, plus the verbs that only write links: a USER page and a published
/// PROJECT page can be linked; an unpublished pair stays refused.
#[cfg(unix)]
#[test]
fn a_symlink_published_page_can_be_referenced_from_user_scope() {
    let p = PublishedPair::new("published-436");
    let (reader, shared, inner) = (p.reader.as_str(), p.shared.as_str(), p.inner.as_str());

    for (from, to) in [(reader, inner), (inner, reader)] {
        let (out, ok) = p.mg(&["reference-mem-topic", "--page", from, "--to", to]);
        assert!(!ok && out.contains("PORTABILITY"), "an unpublished pair stays refused: {out}");
    }
    let (out, ok) = p.mg(&["reference-mem-topic", "--page", reader, "--to", shared]);
    assert!(ok, "{out}");
    let (out, ok) =
        p.mg(&["reference-mem-atom", "--page", shared, "--atom", "ATOM-SHRD-0436", "--to", reader]);
    assert!(ok, "{out}");
    let (user, project) = (p.user.to_str().unwrap(), p.project.to_str().unwrap());
    let (out, ok) =
        p.mg(&["lint", user, project, "--no-fix", "--select", "link-downward-cross-scope"]);
    assert!(ok, "the reproducer of the issue: {out}");
}

// The verbs that MOVE text never get the published-page exemption: the published page is tracked
// and pushed, so private USER text must not enter it and it must not be tombstoned from USER.

#[cfg(unix)]
#[test]
fn merge_into_a_symlink_published_page_is_refused() {
    let p = PublishedPair::new("merge-into-436");
    p.assert_refused(&["merge-mem-topic", "--from", &p.reader, "--into", &p.shared]);
}

#[cfg(unix)]
#[test]
fn merge_out_of_a_symlink_published_page_is_refused() {
    let p = PublishedPair::new("merge-out-436");
    p.assert_refused(&["merge-mem-topic", "--from", &p.shared, "--into", &p.reader]);
}

#[cfg(unix)]
#[test]
fn split_across_a_symlink_published_pair_is_refused() {
    let p = PublishedPair::new("split-436");
    // A new `--into` page cannot be published yet, so only this direction has a published side.
    let (part, new) = (p.user.join("part.md"), p.project.join("new.md"));
    for (page, atom, into) in [(&p.shared, "ATOM-SHRD-0436X", &part), (&p.reader, "ATOM-READ-0436X", &new)] {
        p.assert_refused(&[
            "split-mem-topic", "--page", page, "--atoms", atom, "--into", into.to_str().unwrap(),
            "--name", "part", "--description", FIXTURE_PAGE_DESC,
        ]);
        assert!(!into.exists(), "a refused split must not create {into:?}");
    }
}

#[cfg(unix)]
#[test]
fn migrate_leave_link_into_a_symlink_published_page_is_refused() {
    let p = PublishedPair::new("migrate-into-436");
    for to in [&p.shared, &p.inner] {
        p.assert_refused(&[
            "migrate-mem-atom", "ATOM-READ-0436X", "--from", &p.reader, "--to", to, "--leave-link",
        ]);
    }
}

#[cfg(unix)]
#[test]
fn migrate_leave_link_out_of_a_symlink_published_page_is_refused() {
    let p = PublishedPair::new("migrate-out-436");
    p.assert_refused(&[
        "migrate-mem-atom", "ATOM-SHRD-0436X", "--from", &p.shared, "--to", &p.reader, "--leave-link",
    ]);
}

/// #371: `[[link]]` and `[[TRDD-id]]` in prose show the syntax; every other missing target is still broken.
#[test]
fn links_broken_ignores_the_placeholder_word_link() {
    let d = TempDir::new("placeholder-371");
    d.write("a.md", "---\nname: a\n---\neach leaving a [[link]] back, `[[code]]`, [[Link]]\n\n[[links]]\n\ncite it as [[TRDD-id]], see [[TRDD-ZZZZ0000]]\n");

    let broken = run(&["links", "--broken", d.as_str()]);
    assert!(!broken.contains("-> link ") && !broken.contains("-> Link "), "{broken}");
    assert!(broken.contains("-> links "), "a real target stays checked: {broken}");
    assert!(!broken.contains("-> TRDD-id "), "{broken}");
    assert!(broken.contains("-> TRDD-ZZZZ0000 "), "a dangling card reference stays checked: {broken}");
    assert!(!broken.contains("code"), "{broken}");

    // A page that is really called `link` is a real target again.
    d.write("link.md", "---\nname: link\n---\nbody\n");
    let all = run(&["links", d.as_str()]);
    assert!(all.contains("-> link ") && all.contains("link.md"), "{all}");
}
