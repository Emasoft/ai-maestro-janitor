# C0RSMPRG resume-wake status
## Before-fix failing output
```
___________ test_a_policy_refusal_is_logged_as_noop_not_fire_failed ____________
    def test_a_policy_refusal_is_logged_as_noop_not_fire_failed(tmp_path, monkeypatch) -> None:
>       assert "resume-wake: NOOP" in log and "FIRE-FAILED" not in log
E       assert ('resume-wake: NOOP' in "[2026-10-11T01:23:50+0200] [s:f8d8606a] pane_transcript_path: no mapping for pane '%5'\n[2026-10-11T01:23:50+0200] [s:f8d8606a] resume-wake: FIRE-FAILED /janitor-resume for proj\n")
__________ test_a_channel_failure_is_logged_as_failed_with_no_stamps ___________
    def test_a_channel_failure_is_logged_as_failed_with_no_stamps(tmp_path, monkeypatch) -> None:
        """A keystroke the channel does not accept is logged FAILED, and no stamp is written."""
>       assert "resume-wake: FAILED" in _daemon_log(tmp_path)
E       assert 'resume-wake: FAILED' in "[2026-10-11T01:23:50+0200] [s:f8d8606a] pane_transcript_path: no mapping for pane '%5'\n[2026-10-11T01:23:53+0200] [s..._wake: ok (observed idle)\n[2026-10-11T01:23:53+0200] [s:f8d8606a] resume-wake: FIRE-FAILED /janitor-resume for proj\n"
E        +  where "[2026-10-11T01:23:50+0200] [s:f8d8606a] pane_transcript_path: no mapping for pane '%5'\n[2026-10-11T01:23:53+0200] [s..._wake: ok (observed idle)\n[2026-10-11T01:23:53+0200] [s:f8d8606a] resume-wake: FIRE-FAILED /janitor-resume for proj\n" = _daemon_log(PosixPath('/private/var/fol
FAILED tests/test_daemon_resume_wake.py::test_a_policy_refusal_is_logged_as_noop_not_fire_failed
FAILED tests/test_daemon_resume_wake.py::test_a_channel_failure_is_logged_as_failed_with_no_stamps
2 failed, 16 deselected in 3.29s
```
## Diff (my files)
```diff
diff --git a/scripts/daemon.py b/scripts/daemon.py
index 477ce195..0d551103 100755
--- a/scripts/daemon.py
+++ b/scripts/daemon.py
@@ -2367,21 +2367,28 @@ def _resume_wake_pass(fleet: list, now: int, *, fire: bool) -> None:
                 # queueing it behind the wall; no dedupe/coverage stamp is written then, so
                 # dispatch keeps this session on the FAST cron (MF4 fail-open) and the cron
                 # stays the trigger — the same shape the pre-existing guards above take.
-                if pane_actuate.act(
+                outcome = pane_actuate.act(
                     inst.terminal,
                     pane_actuate.Event.RESUME_WAKE,
                     command=fleet_inject.action_to_command("resume"),
                     command_plan=plan,
                     project_dir=root,
                     log=lambda m, _l=label: state.log_line("daemon", f"resume-wake: {_l} {m}"),
-                ).status is pane_actuate.OutcomeStatus.DONE:
+                )
+                if outcome.status is pane_actuate.OutcomeStatus.DONE:
                     state.atomic_write(dedupe, str(since))  # dedupe: injected for THIS window
                     state.atomic_write(covered, str(now))   # coverage PROVEN → dispatch may demote
                     state.log_line(
                         "daemon", f"resume-wake: FIRED /janitor-resume → {plan['channel']} for {label}"
                     )
                 else:
-                    state.log_line("daemon", f"resume-wake: FIRE-FAILED /janitor-resume for {label}")
+                    # The status word, not a binary: a policy refusal (NOOP) and a broken channel
+                    # (FAILED) are different facts for the reader of this log (TRDD-C0RSMPRG).
+                    state.log_line(
+                        "daemon",
+                        f"resume-wake: {outcome.status.value.upper()} /janitor-resume → "
+                        f"{plan['channel']} for {label} (touched={outcome.touched})",
+                    )
             else:
                 # Already injected /janitor-resume for THIS window; the enqueued command is the
                 # armed wake. Re-stamp coverage EVERY beat so the session's cron stays demoted
diff --git a/tests/test_daemon_resume_wake.py b/tests/test_daemon_resume_wake.py
index 8f0c0e8b..85b19b2d 100644
--- a/tests/test_daemon_resume_wake.py
+++ b/tests/test_daemon_resume_wake.py
@@ -318,3 +318,40 @@ def test_rotation_evidence_is_fail_CLOSED_on_absent_or_future_stamps(tmp_path, m
     assert gs.rotation_succeeded_within(600, now=now) is False       # future-dated
     gs.record_rotation_success(now)
     assert gs.rotation_succeeded_within(600, now=now) is True        # the positive control
+
+
+# --------------------------------------------------------------------------- #
+# the log names the outcome status, not a FIRED/FIRE-FAILED binary (TRDD-C0RSMPRG)
+# --------------------------------------------------------------------------- #
+def _daemon_log(tmp_path: Path) -> str:
+    return "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "logs").rglob("*") if p.is_file())
+
+
+def test_a_policy_refusal_is_logged_as_noop_not_fire_failed(tmp_path, monkeypatch) -> None:
+    """A pane showing a pending human decision is REFUSED by the policy: logged NOOP, no stamps."""
+    root = tmp_path / "proj"
+    sd = _rl(root)
+    fired = _setup(monkeypatch, tmp_path, [_inst("healthy", root, {"tmux_pane": "%5"})])
+    frame = (_PROJECT_ROOT / "tests" / "fixtures" / "pane_frames"
+             / "synthetic-awaiting-permission.txt").read_text(encoding="utf-8")
+    monkeypatch.setattr(daemon.fleet_inject.terminal_trigger, "read_pane_text", lambda rt: frame)
+    daemon.task_session_liveness()
+
+    log = _daemon_log(tmp_path)
+    assert _resume_fires(fired) == []
+    assert "resume-wake: NOOP" in log and "FIRE-FAILED" not in log
+    assert not (sd / "daemon-resume-wake.ts").exists()
+    assert not (sd / "daemon-wake-covered.ts").exists()
+
+
+def test_a_channel_failure_is_logged_as_failed_with_no_stamps(tmp_path, monkeypatch) -> None:
+    """A keystroke the channel does not accept is logged FAILED, and no stamp is written."""
+    root = tmp_path / "proj"
+    sd = _rl(root)
+    _setup(monkeypatch, tmp_path, [_inst("healthy", root, {"tmux_pane": "%5"})])
+    monkeypatch.setattr(daemon.fleet_inject, "fire", lambda plan: False)
+    daemon.task_session_liveness()
+
+    assert "resume-wake: FAILED" in _daemon_log(tmp_path)
+    assert not (sd / "daemon-resume-wake.ts").exists()
+    assert not (sd / "daemon-wake-covered.ts").exists()
```
## pytest
```
........................................................................ [ 90%]
................                                                         [100%]
160 passed in 20.17s
```
## ruff
```
All checks passed!
```
## mypy
```
scripts/hooks/on-prompt-submit-user-mem.py:106: note: By default the bodies of untyped functions are not checked, consider using --check-untyped-defs  [annotation-unchecked]
scripts/hooks/on-prompt-submit-autorecall.py:92: note: By default the bodies of untyped functions are not checked, consider using --check-untyped-defs  [annotation-unchecked]
Success: no issues found in 536 source files
```
## pyright
```
0 errors, 0 warnings, 0 informations
```
## Sweep FIRE-FAILED
- daemon.py:2123 session-liveness binary (untouched, per brief)
- daemon.py:2454 fleet-stop binary (untouched, per brief)
- fleet_inject.py:527 docstring, tests/test_fleet_inject.py:176,246 docstrings: about fire() failure in other paths, not resume-wake; unchanged
- No parser/doc/skill reads 'resume-wake: FIRE-FAILED'.
## Not done
- full suite not run. fastedit refused the keep-marker edit; used Edit tool. Other modified files in git status (design/, memory) are not mine.
