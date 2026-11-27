---
trdd-id: 3092LQ5N
title: janitor-agent harness tool wraps the Agent tool and overrides any subagent frontmatter field per launch
column: design
status: tasked
created: 2026-11-27T07:15:57+0100
updated: 2026-11-27T10:29:05+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-27T07:15:57+0100
---

# janitor-agent harness tool wraps the Agent tool and overrides any subagent frontmatter field per launch

Owner order 2026-11-27 (verbatim): "ok. anyway, do you know that mods can dynamically change the settings of the subagents as they are launched, overriding their defaults? there is nothing mods cannot do. maybe the janitor should be add the option to enforce the permissions settings of the subagents as it wants. a wrapper tool (wrapped around the Agent tool) may be created, named for example janitor-agent , that would offer the option to configure all fields of the frontmatter, including the metadata, in any way we want, overriding both the agent actual .md file frontmatter and the claude code settings defaults. Ask the mods-expert-developer-agent to implement such new harness tool."

Target:
- A janitor-shipped mod that registers a harness tool named janitor-agent, wrapping the Agent tool.
- Its input can set every agent frontmatter field (permissionMode, model, effort, tools, disallowedTools, skills, memory, isolation, metadata and the rest) for that one launch, overriding the agent .md frontmatter and the Claude Code settings defaults.
- A janitor policy can enforce a permission mode on subagents (owner goal: subagents stop stalling on permission prompts; related TRDD-A8MKURHM, TRDD-JM1U649N).

Open questions for the mods agent to settle from the mods docs before code:
1. Which mod surface does this: a registered tool ($.tool.register) that launches the agent, or a call intercept on the Agent tool that rewrites its launch settings, or both.
2. Which frontmatter fields the mod API can actually override per launch, measured, not assumed.
3. Where it lives in the janitor plugin and how it is tested on the terminal and Desktop surfaces.

## Acceptance
- [ ] design answers 1-3 recorded on this card, each backed by a doc reference or a measured probe
- [ ] janitor-agent tool implemented with tests
- [ ] a subagent launched through it with permissionMode bypassPermissions runs a write tool without a prompt, measured in a probe session

## Approval log

- 2026-11-27T07:15:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Design answers and decisions 2026-11-27

Design answers (from reports_dev/mods-expert-developer-agent/20261127_074039+0100-janitor-agent-design.md, agent report 20261127_075546+0100-janitor-agent.md, Claude Code 2.1.332): (1) surface is both a registered tool ($.tool.register) and a one-launch agent type ($.agent.register) dispatched through $.agent.call, plus agent.spawn rewrite (model, cwd) and tool.check keyed by agentId; (2) MEASURED per launch: tools, model, permissionMode acceptEdits (engine honours it), bypassPermissions (engine refuses on a registered type, so the mod turns core ask verdicts into allow for that subagent), hooks (honoured and run with no permission check, so capped); set only through the registered type: disallowedTools, effort, mcpServers, maxTurns, skills, memory, isolation, system prompt; not settable: color, experimental.cacheTtl; metadata accepted with no effect; (3) code lives in hooks/janitor-agent/ with 39 tests run by claude plugin test in a temp assembly. Acceptance evidence so far: one headless pair, control native Agent Write denied (wrote=no), treatment janitor-agent bypassPermissions Write allowed (wrote=yes). Main-agent decisions before it ships: (a) options default OFF and the cap defaults to default, so no launch can escalate over the parent until the owner raises it; (b) measure a held bypass subagent writing under .git/ and .claude/ (protected paths that real bypass still asks for) and keep those asks; (c) repeat each acceptance arm 3 times with the exact settings difference stated; (d) add janitor-agent to _MOD_TESTS in scripts/publish.py and _MIN_PASSED in scripts/run_secret_shield_tests.py; (e) wiring needs one combined hooks module (hooks.json modules takes one path; liveness and secret-shield share it). Until (a)-(e) are done the mod stays unwired.
Increment 1 landed (unwired): hooks/janitor-agent/{logic.ts,register.ts,tests/janitor-agent.test.ts}, plugin.json options janitor_agent_enabled (default false), janitor_agent_max_permission (default default), subagent_permission_policy (default off), all marked not active; janitor-agent added to the release gate (_MOD_TESTS, floor 42). Verified by the main agent: run_secret_shield_tests.py --mod janitor-agent 42 pass 0 fail, ruff clean, plugin.json parses, claude plugin validate exit 0. Per the agent report (not re-run by the main agent): 19 of 19 mutations red; protected paths on the final code, build 2.1.332, 2 runs per arm, held bypass matched real bypass on 5 steps (plain file, .claude/, .git/ written; explicit ask rule and critical-path rmdir still asked); acceptance 3 runs per arm, control wrote nothing, janitor-agent wrote each time, settings identical between arms. Open: wiring (hooks.json takes one modules path, shared with liveness and secret-shield), Desktop surface untested, the ask-reason allowlist depends on Claude Code ask wording.
