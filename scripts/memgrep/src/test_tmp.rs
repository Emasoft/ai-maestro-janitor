//! Test-only cleanup of temp folders (#420: unit tests left hundreds of `memgrep-*` folders).

use std::cell::RefCell;
use std::path::{Path, PathBuf};

/// Removes its folder when dropped.
struct RemoveOnDrop(PathBuf);

impl Drop for RemoveOnDrop {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

thread_local! {
    // The test harness runs each test on its own thread, so these drop when the test ends,
    // whether it passed or panicked.
    static GUARDS: RefCell<Vec<RemoveOnDrop>> = const { RefCell::new(Vec::new()) };
}

/// Remove `dir` when the current test ends. Returns `dir`, so a fixture helper can wrap its
/// last expression.
pub(crate) fn remove_after_test<P: AsRef<Path>>(dir: P) -> P {
    GUARDS.with(|g| g.borrow_mut().push(RemoveOnDrop(dir.as_ref().to_path_buf())));
    dir
}

/// A fresh, empty temp folder that is removed when the current test ends.
pub(crate) fn temp_dir(tag: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("memgrep-{tag}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).expect("create test temp folder");
    remove_after_test(dir)
}

#[test]
fn a_test_temp_folder_is_removed_when_its_thread_ends() {
    let dir = std::thread::spawn(|| temp_dir("guard-420")).join().unwrap();
    assert!(!dir.exists(), "{}", dir.display());
}

#[test]
fn every_temp_folder_made_in_src_is_registered_for_removal() {
    // A test that builds its folder by hand and only deletes it on its last line leaves it behind
    // when it fails (janitor#420). The needle is split so that this test does not match itself.
    let needle = concat!("env::temp", "_dir()");
    let mut pending = vec![Path::new(env!("CARGO_MANIFEST_DIR")).join("src")];
    let mut unregistered = Vec::new();
    while let Some(path) = pending.pop() {
        if path.is_dir() {
            pending.extend(std::fs::read_dir(&path).expect("list sources").map(|e| e.expect("dir entry").path()));
            continue;
        }
        if path.extension().is_none_or(|x| x != "rs") {
            continue; // e.g. a Finder metadata file, which is not UTF-8
        }
        let text = std::fs::read_to_string(&path).expect("read source file");
        let lines: Vec<&str> = text.lines().collect();
        for (i, line) in lines.iter().enumerate() {
            if line.contains(needle) && !lines[i..].iter().take(10).any(|l| l.contains("remove_after_test")) {
                unregistered.push(format!("{}:{}", path.display(), i + 1));
            }
        }
    }
    assert!(unregistered.is_empty(), "wrap these in test_tmp::remove_after_test: {unregistered:?}");
}
