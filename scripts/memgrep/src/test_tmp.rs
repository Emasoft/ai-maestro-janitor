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
