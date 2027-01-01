# Issue codes for spawn-watch (TRDD-JA7BSWQK)

Add these four rows to `design/specs/issue-codes.toml`, then run `uv run scripts/build_issue_codes.py --write` and commit the generated files with them.

They have no `kind`: the chore writes ledger entries itself and never calls `raise_issue`, so they are documentation rows, not ticket templates.

```toml
[[issue]]
code = "SPAWN-001"
name = "the-janitor-itself-starts-too-many-processes"
family = "SPAWN"
severity = "HIGH"
fix = "none"
gate_floor = false
emitter = "janitor:spawn-watch"
summary = "the janitor itself starts 8 or more processes per second"
why = "A process storm slows every session on the machine, and the janitor exists to prevent that."
fix_text = "Find the hook, detector or daemon chore named by the command shape and replace its per-item process starts with one call for all items, or with code in the same process."

[[issue]]
code = "SPAWN-002"
name = "a-plugin-or-herdr-mod-starts-too-many-processes"
family = "SPAWN"
severity = "HIGH"
fix = "none"
gate_floor = false
emitter = "janitor:spawn-watch"
summary = "a plugin or Herdr mod starts 8 or more processes per second"
why = "It ran at this rate in two samples in a row, 15 minutes apart, so it is a standing cost for every session and not a burst."
fix_text = "Batch or cache the command named by the command shape in the plugin or mod. For a plugin of another owner, update it, switch it off, or tell its author."

[[issue]]
code = "SPAWN-003"
name = "a-command-of-this-project-starts-too-many-processes"
family = "SPAWN"
severity = "MEDIUM"
fix = "none"
gate_floor = false
emitter = "janitor:spawn-watch"
summary = "a command run by a session of this project starts 40 or more processes per second"
why = "It ran at this rate in three samples in a row, which is longer than a normal test run or build."
fix_text = "Check whether the command is still needed. If it is, replace its per-item process starts with one call for all items."

[[issue]]
code = "SPAWN-004"
name = "a-script-or-program-on-this-machine-starts-too-many-processes"
family = "SPAWN"
severity = "HIGH"
fix = "none"
gate_floor = false
emitter = "janitor:spawn-watch"
summary = "a script or program outside every plugin starts 8 or more processes per second"
why = "It slows every session on the machine, and no repository or project can be told about it."
fix_text = "Find what runs the named script or program, then make it run less often or start fewer processes."
```
