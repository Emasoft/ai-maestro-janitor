---
trdd-id: 0FM50EAW
title: Align the janitor with Claude Code changelog changes of the last 30 days
column: backburner
status: tasked
created: 2026-10-02T19:44:52+0200
updated: 2026-12-27T17:28:20+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-02T19:44:52+0200
project-id: ai-maestro-janitor
---

# Align the janitor with Claude Code changelog changes of the last 30 days

## User instruction (verbatim, 2026-10-02)
> update the project to align and take advantage of the following recent changes (from 30 days ago till now) of claude code:
> https://code.claude.com/docs/en/changelog.md
> Be sure to delegate. fan out subagents. use tldr-code skill, fastedit skill, jgrep skill and quicksilver skill to save tokens.

## Scope
Window: Claude Code releases from 2026-09-02 to 2026-10-02. For each changelog entry decide: affects janitor (hooks, cron/CronCreate, SessionStart/clear, plugin cache/update, keychain/OAuth, compaction, subagents, settings), opportunity to adopt, or not relevant. Prior knowledge: wikimem page project_janitor_cc_changelog_currency in .claude/project/memory.

## Execution notes
Queued behind the OAuth rotator root-cause fix and the open-GitHub-issues fix plan (ordering chosen by the main agent 2026-10-02, not ranked by the owner). Execute as fan-out: one subagent per changelog cluster, scan-then-act, workers use tldr / jgrep / quicksilver (qs.mjs) to locate and fastedit to write.

## Acceptance
Every in-window changelog entry classified in a report under reports/cc-changelog/; each adoption/fix lands as its own commit referencing this TRDD; uv run pytest, ruff, mypy, pyright clean.
The report lists the count of in-window releases and changelog entries, taken from the changelog itself, and classifies exactly that many.
Each adopted change names one observable check run on this host (a real session, real hooks or a real cron fire), with its output recorded in the report; a passing test suite alone does not satisfy this.

## Approval log

- 2026-10-02T19:44:52+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T17:28:14+0100 by main-agent@ai-maestro-janitor: handed over from TRDD-5Q24T9SO, none of it checked against the changelog: ADOPT-1 (native memory cleaning, 2.1.284), ADOPT-3 (native guard for dangerous rm, 2.1.281), ADOPT-5 (native prompt audit, 2.1.283), ADOPT-6 (native marketplace update for private repositories, 2.1.280), ADOPT-7 (safe native npm plugin install, 2.1.275), ADOPT-11 (spend limit telemetry, 2.1.284), BREAK-4 (memory reads outside the working folders ask first, 2.1.257), BREAK-5 (tool approval of the janitor withdrawn under a managed policy, 2.1.284). Source: the triage 20260929_022045 in reports_dev/changelog-align (private). A free model wrote it and got versions wrong, so each line has to be checked first.
