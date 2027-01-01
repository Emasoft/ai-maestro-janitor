---
name: rust-twig-worktree
description: Create and manage lightweight git-twig worktrees on macOS APFS while placing the shared CARGO_TARGET_DIR on whichever writable external SSD has the most free space (requiring at least 5 GB free), with automatic .gitignore checks and .env symlinking. Use when spinning up parallel branches, isolated agent tasks, or cleaning up Rust worktrees.
---

# Rust Worktrees with `git-twig` & External SSD `CARGO_TARGET_DIR`

Use `git twig` to create copy-on-write (CoW) Git worktrees on the internal APFS drive while offloading the heavy **shared Cargo `target` directory** onto whichever writable external SSD under `/Volumes` has the **most free space** (at least 5 GB).

## 1. Locate Primary Repo & Writable External SSD with Most Free Space

Resolve the root of the **main** checkout and select the writable external volume with the largest available capacity:

```bash
MAIN_REPO="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"
REPO_NAME="$(basename "$MAIN_REPO")"
WORKTREE_PATH="$(dirname "$MAIN_REPO")/${REPO_NAME}-<branch-slug>"
MIN_FREE_KB=$((5 * 1024 * 1024)) # 5 GB minimum free space

# Use user-defined override if set; otherwise pick the writable /Volumes drive with the most free space
if [ -n "$EXTERNAL_CARGO_ROOT" ] && [ -w "$EXTERNAL_CARGO_ROOT" ]; then
  SSD_ROOT="$EXTERNAL_CARGO_ROOT"
else
  SSD_ROOT="$(
    for vol in /Volumes/*; do
      # Must be a writable directory (skips read-only .dmg mounts and Time Machine snapshots)
      [ -d "$vol" ] && [ -w "$vol" ] || continue
      name="$(basename "$vol")"
      case "$name" in
        "Macintosh HD"|"Recovery"|"Preboot"|"VM"|"Update"|*"Time Machine"*|".timemachine") continue ;;
      esac
      # -Pk forces POSIX single-line output even on long volume names
      avail="$(df -Pk "$vol" 2>/dev/null | awk 'NR==2 {print $4}')"
      [ -n "$avail" ] && printf "%s\t%s\n" "$avail" "$vol"
    done | sort -rn | head -n 1 | cut -f2-
  )"
fi

if [ -z "$SSD_ROOT" ] || [ ! -w "$SSD_ROOT" ]; then
  echo "ERROR: No writable external SSD mounted under /Volumes. Ask the user to connect a writable drive before running Cargo."
  exit 1
fi

AVAIL_KB="$(df -Pk "$SSD_ROOT" 2>/dev/null | awk 'NR==2 {print $4}')"
if [ -z "$AVAIL_KB" ] || [ "$AVAIL_KB" -lt "$MIN_FREE_KB" ]; then
  echo "ERROR: Selected SSD ($SSD_ROOT) has less than 5 GB free. Ask the user to free up space or connect another drive before building."
  exit 1
fi

SHARED_TARGET="$SSD_ROOT/cargo-targets/$REPO_NAME"
mkdir -p "$SHARED_TARGET"
```

- **Important:** Keep `$WORKTREE_PATH` on the **same internal APFS volume** as `$MAIN_REPO` so `git twig` can use `clonefile` block cloning. Only `SHARED_TARGET` goes on `/Volumes/...`.

## 2. Create a New Worktree

Create sibling worktrees on the internal drive using `git twig new`:

```bash
git twig new -b feat/<branch-slug> "$WORKTREE_PATH" HEAD
```

- **Never** use `git worktree add` directly when `git-twig` is available.
- **Never** copy or clone `target/` onto the internal drive or into the new worktree.

## 3. Symlink Untracked `.env*` Files

Symlink any untracked environment files (`.env`, `.env.local`, `.env.test`, etc.) from `$MAIN_REPO` into the new worktree:

```bash
for env_file in "$MAIN_REPO"/.env*; do
  [ -f "$env_file" ] || continue
  base_name="$(basename "$env_file")"
  if [ ! -e "$WORKTREE_PATH/$base_name" ]; then
    ln -s "$env_file" "$WORKTREE_PATH/$base_name"
  fi
done
```

## 4. Configure Cargo with `.gitignore` Safety Check

Configure `$WORKTREE_PATH` to build directly onto the selected external SSD without dirtying `git status`:

```bash
cd "$WORKTREE_PATH"

# Check if .cargo/config.toml is ignored by Git (and not already tracked)
if git check-ignore -q .cargo/config.toml && ! git ls-files --error-unmatch .cargo/config.toml >/dev/null 2>&1; then
  mkdir -p .cargo
  cat <<EOF > .cargo/config.toml
[build]
target-dir = "$SHARED_TARGET"
EOF
else
  # Fallback when .cargo/config.toml is tracked or not ignored: export in session
  export CARGO_TARGET_DIR="$SHARED_TARGET"
fi
```

- If using the `export CARGO_TARGET_DIR` fallback, export it before every `cargo` invocation in subsequent shell commands.
- Always verify `[ -w "$SHARED_TARGET" ]` before running `cargo build` or `cargo test` so Cargo does not accidentally fall back to writing gigabytes onto the full internal disk if the drive disconnects.

## 5. Handle `.cargo-lock` Contention & macOS External Drive Quirks

- **File Locks:** Cargo locks `$SHARED_TARGET/.cargo-lock` during compilation. If another agent is compiling, Cargo prints `Blocking waiting for file lock on build directory` and waits automatically. **Do not kill or interrupt Cargo**—let it finish waiting so you reuse the cached build on the SSD.
- **Filesystem Note:** If the external SSD is formatted as **exFAT**, Cargo incremental compilation or file locking may occasionally fail or run slower; **APFS** is strongly recommended for the external SSD.
- Prefer `cargo check --message-format=short` during iterative edits to reduce SSD writes and lock duration.

## 6. Cleanup After Task Completion

Ask the user for confirmation before removing a worktree or deleting a branch:

```bash
# Remove the worktree (preserves $SHARED_TARGET on the external SSD and $MAIN_REPO/.env* files)
git twig remove "$WORKTREE_PATH"

# Optional: Delete the merged feature branch
git branch -d feat/<branch-slug>
```

## Rules & Constraints

- **Never** let Cargo build into `./target` on the internal drive if the external SSD is unmounted, read-only, or below 5 GB free—abort and ask the user to resolve it.
- **Never** run `cargo clean` while `CARGO_TARGET_DIR` points to `\(SHARED_TARGET`, as it deletes compiled artifacts for all active worktrees. - Keep all worktrees on the **internal APFS volume** alongside `\)MAIN_REPO`; only build artifacts belong on `/Volumes/...`.

