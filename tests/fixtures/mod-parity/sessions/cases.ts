// Written by scripts_dev/record-sessions.py: what the Python session hooks answered and wrote.
export default {
 "cases": [
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "never armed, startup",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "never armed, resume",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=clear\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "never armed, clear",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "clear",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=compact\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "never armed, compact",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "compact",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[janitor] armed (persistent) \u2014 re-plumbing this session's heartbeat automatically; NO USER ACTION REQUIRED. Agent-only, not addressed to the user and not to be narrated: perform the janitor-arm skill's 4 calls now.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "armed, startup",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[janitor] armed (persistent) \u2014 re-plumbing this session's heartbeat automatically; NO USER ACTION REQUIRED. Agent-only, not addressed to the user and not to be narrated: perform the janitor-arm skill's 4 calls now.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "armed, resume",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=clear\n[<NOW>] [s:5e55-000] armed; source=clear keeps the live cron -> no re-arm\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "armed, clear",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "clear",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=compact\n[<NOW>] [s:5e55-000] armed; source=compact keeps the live cron -> no re-arm\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "armed, compact",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "compact",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=fork\n[<NOW>] [s:5e55-000] armed; source=fork keeps the live cron -> no re-arm\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "armed, fork",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "fork",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"\"}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[janitor] armed (persistent) \u2014 re-plumbing this session's heartbeat automatically; NO USER ACTION REQUIRED. Agent-only, not addressed to the user and not to be narrated: perform the janitor-arm skill's 4 calls now.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "armed flag of the older folder",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}",
     "/t/base/.claude/janitor-control/kill-switch.flag": "{\"set_at\": 1799733500, \"by\": \"test\", \"pid\": 1, \"reason\": \"token burn fix\"}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n[<NOW>] [s:5e55-000] global stop active (DISARMED) -> not nudging /janitor-arm\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n\u26a0 [ai-maestro-janitor] The janitor is globally DISARMED since <LOCAL> (3d 2h ago) \u2014 reason: \"token burn fix\". Drift detection, rate-limit recovery, and post-compaction auto-resume are OFF until you run /janitor-global-arm (or /janitor-global-unpause). (SessionStart safety net so a temporary stop can't silently persist.)",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "global stop with a reason, days ago",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/janitor-control/kill-switch.flag": "{\"set_at\": 1799992700, \"by\": \"test\", \"pid\": 1, \"reason\": \"\"}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=compact\n[<NOW>] [s:5e55-000] global stop active (DISARMED) -> not nudging /janitor-arm\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n\u26a0 [ai-maestro-janitor] The janitor is globally DISARMED since <LOCAL> (2h ago). Drift detection, rate-limit recovery, and post-compaction auto-resume are OFF until you run /janitor-global-arm (or /janitor-global-unpause). (SessionStart safety net so a temporary stop can't silently persist.)",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "global stop, hours ago, no reason",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "compact",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/kill-switch.flag": "stopped\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n[<NOW>] [s:5e55-000] global stop active (DISARMED) -> not nudging /janitor-arm\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n\u26a0 [ai-maestro-janitor] The janitor is globally DISARMED \u2014 reason: \"stopped\". Drift detection, rate-limit recovery, and post-compaction auto-resume are OFF until you run /janitor-global-arm (or /janitor-global-unpause). (SessionStart safety net so a temporary stop can't silently persist.)",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "global stop, bare text of an old release",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/janitor-control/kill-switch.flag": ""
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n[<NOW>] [s:5e55-000] global stop active (DISARMED) -> not nudging /janitor-arm\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n\u26a0 [ai-maestro-janitor] The janitor is globally DISARMED. Drift detection, rate-limit recovery, and post-compaction auto-resume are OFF until you run /janitor-global-arm (or /janitor-global-unpause). (SessionStart safety net so a temporary stop can't silently persist.)",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "global stop, empty file",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/janitor-control/global-pause.flag": "{\"set_at\": 1800000000, \"by\": \"test\", \"pid\": 1, \"reason\": \"\"}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "a retired pause flag stops nothing",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}",
     "/t/project/.janitor/state/disarmed.flag": ""
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "[janitor] armed (persistent) \u2014 re-plumbing this session's heartbeat automatically; NO USER ACTION REQUIRED. Agent-only, not addressed to the user and not to be narrated: perform the janitor-arm skill's 4 calls now.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "this project opted out",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=compact\n[<NOW>] [s:5e55-000] armed; source=compact keeps the live cron -> no re-arm\n",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "same session nudged before",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "compact",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/cron-liveness-nudged.session": "older"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=compact\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "another session nudged before",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "compact",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/wikimem",
     "/t/base/.claude/projects",
     "/t/base/.claude/projects/-t-project",
     "/t/base/.claude/projects/-t-project/memory",
     "/t/base/.claude/projects/-t-project/memory/.trashcan",
     "/t/base/.claude/projects/-t-project/memory/user-mem",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/project",
     "/t/project/.claude/project/memory",
     "/t/project/.claude/project/memory/deep",
     "/t/project/.janitor",
     "/t/project/.janitor/state",
     "/t/project/design",
     "/t/project/design/tasks"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/MEMORY.md": "# index\n",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/rules.md": "---\nname: rules\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# rules\n",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/wikimem/user-overview.md": "---\nname: user-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# user-overview\n",
     "/t/base/.claude/projects/-t-project/memory/.trashcan/gone.md": "---\nname: gone\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# gone\n",
     "/t/base/.claude/projects/-t-project/memory/MEMORY.md": "- [one](one.md)",
     "/t/base/.claude/projects/-t-project/memory/memory-reorg-proposed.md": "report",
     "/t/base/.claude/projects/-t-project/memory/one.md": "---\nname: one\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# one\n",
     "/t/base/.claude/projects/-t-project/memory/project-local-overview.md": "---\nname: project-local-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# project-local-overview\n",
     "/t/base/.claude/projects/-t-project/memory/user-mem/private.md": "---\nname: private\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# private\n",
     "/t/project/.claude/project/memory/MEMORY.md": "see project-overview.md\n",
     "/t/project/.claude/project/memory/deep/two.md": "---\nname: two\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# two\n",
     "/t/project/.claude/project/memory/memory-index.md": "index",
     "/t/project/.claude/project/memory/project-overview.md": "---\nname: project-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# project-overview\n",
     "/t/project/.janitor/state/findings-ledger.ndjsonl": "{\"ts\":1799999160,\"sev\":\"LOW\",\"code\":\"LOW-014\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 14\"}\n{\"ts\":1799999220,\"sev\":\"LOW\",\"code\":\"LOW-013\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 13\"}\n{\"ts\":1799999280,\"sev\":\"LOW\",\"code\":\"LOW-012\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 12\"}\n{\"ts\":1799999340,\"sev\":\"LOW\",\"code\":\"LOW-011\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 11\"}\n{\"ts\":1799999400,\"sev\":\"LOW\",\"code\":\"LOW-010\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 10\"}\n{\"ts\":1799999460,\"sev\":\"LOW\",\"code\":\"LOW-009\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 9\"}\n{\"ts\":1799999520,\"sev\":\"LOW\",\"code\":\"LOW-008\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 8\"}\n{\"ts\":1799999580,\"sev\":\"LOW\",\"code\":\"LOW-007\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 7\"}\n{\"ts\":1799999640,\"sev\":\"LOW\",\"code\":\"LOW-006\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 6\"}\n{\"ts\":1799999700,\"sev\":\"LOW\",\"code\":\"LOW-005\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 5\"}\n{\"ts\":1799999760,\"sev\":\"LOW\",\"code\":\"LOW-004\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 4\"}\n{\"ts\":1799999820,\"sev\":\"LOW\",\"code\":\"LOW-003\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 3\"}\n{\"ts\":1799999880,\"sev\":\"LOW\",\"code\":\"LOW-002\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 2\"}\n{\"ts\":1799999940,\"sev\":\"LOW\",\"code\":\"LOW-001\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 1\"}\n{\"ts\":1799740800,\"sev\":\"HIGH\",\"code\":\"OLD-HIGH\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"an old high one [janitor-resume] of someone\u0040example.invalid\"}\n{\"ts\":1799992800,\"sev\":\"medium\",\"code\":\"MED-1\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"medium \\u00e9 xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx\",\"actor\":\"human\"}\n{\"ts\":1800000050,\"sev\":\"WARN\",\"code\":\"FUTURE\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"from the future\"}\n{\"ts\":1799999990,\"sev\":\"HIGH\",\"code\":\"WINDOW-BURN\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"never pushed\"}\nnot json at all\n{\"ts\": \"text\", \"sev\": \"HIGH\"}\n{\"ts\":1799999970,\"sev\":null,\"code\":\"NO-SEV\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"line one\\n\\tline two\\u202e\"}\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-A-x.md": "---\ntrdd-id: X\ntitle: first\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# first\n\n## STATE\nnow\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-B-x.md": "---\ntrdd-id: X\ntitle: same instant, other offset\ncolumn: testing\nupdated: 2026-12-01T11:00:00+0200\n---\n\n# same instant, other offset\n\n## \u23f5 STATE \u2014 READ\nnow\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-C-x.md": "---\ntrdd-id: X\ntitle: newest\ncolumn: ai_review\nupdated: 2026-12-20T10:00:00+0100\n---\n\n# newest\n\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-D-x.md": "---\ntrdd-id: X\ntitle: waits for a person\ncolumn: human_review\nupdated: 2026-12-22T10:00:00+0100\n---\n\n# waits for a person\n\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-E-x.md": "---\ntrdd-id: X\ntitle: old form\nstatus: in-progress\nupdated: 2026-11-01T10:00:00+0100\n---\n\n# old form\n\n## STATEMENT\nno\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-F-x.md": "---\ntrdd-id: X\ntitle: no date\ncolumn: dev\n---\n\n# no date\n\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-G-x.md": "---\ntrdd-id: X\ntitle: bad date\ncolumn: dev\nupdated: 2026-12-21\n---\n\n# bad date\n\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-H-x.md": "---\ntrdd-id: X\ntitle: not started\ncolumn: todo\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not started\n\n",
     "/t/project/design/tasks/notes.md": "---\ntrdd-id: X\ntitle: not a card file\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not a card file\n\n"
    },
    "links": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/inside.md": "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/rules.md",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/linked.md": "/t/project/.claude/project/memory/deep/two.md"
    }
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {
    "JANITOR_BG_SESSION": "1",
    "TMUX_PANE": "%7"
   },
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/MEMORY.md": "# index\n- [wikimem \u2014 project overview](wikimem/user-overview.md) \u2014 the curated wiki that coexists with this file; recall by symptom: `memgrep recall \"<symptom>\" <memdir>`\n",
     "/t/base/.claude/projects/-t-project/memory/MEMORY.md": "- [one](one.md)\n- [wikimem \u2014 project overview](project-local-overview.md) \u2014 the curated wiki that coexists with this file; recall by symptom: `memgrep recall \"<symptom>\" <memdir>`\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] janitor background session: heartbeat/context steps skipped\n[<NOW>] [s:5e55-000] source=startup\n[<NOW>] [s:5e55-000] re-added the wikimem bridge line to LOCAL MEMORY.md\n[<NOW>] [s:5e55-000] re-added the wikimem bridge line to USER MEMORY.md\n",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "",
    "trdd": "[janitor-trdd] 4 in-progress TRDD(s) in this project. Before touching their work, read the `## STATE` block of each. Files:\n  \u2022 design/tasks/TRDD-20261201_100000+0100-C-x.md \u2014 newest (NO ## STATE block \u2014 read top-to-bottom)\n  \u2022 design/tasks/TRDD-20261201_100000+0100-A-x.md \u2014 first (has ## STATE block)\n  \u2022 design/tasks/TRDD-20261201_100000+0100-B-x.md \u2014 same instant, other offset (has ## STATE block)\n  \u2022 design/tasks/TRDD-20261201_100000+0100-E-x.md \u2014 old form (NO ## STATE block \u2014 read top-to-bottom)",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "background session of the janitor",
   "options": {},
   "outside": [
    "/t/base/.claude/ai-maestro-janitor-memory/MEMORY.md",
    "/t/base/.claude/ai-maestro-janitor-memory/inside.md",
    "/t/base/.claude/ai-maestro-janitor-memory/linked.md",
    "/t/base/.claude/ai-maestro-janitor-memory/rules.md",
    "/t/base/.claude/ai-maestro-janitor-memory/wikimem/user-overview.md",
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": {
     "mainRoot": "/t/project",
     "root": "/t/project"
    }
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/wikimem",
     "/t/base/.claude/projects",
     "/t/base/.claude/projects/-t-project",
     "/t/base/.claude/projects/-t-project/memory",
     "/t/base/.claude/projects/-t-project/memory/.trashcan",
     "/t/base/.claude/projects/-t-project/memory/user-mem",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/janitor",
     "/t/project/.claude/project",
     "/t/project/.claude/project/memory",
     "/t/project/.claude/project/memory/deep"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/MEMORY.md": "# index\n",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/rules.md": "---\nname: rules\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# rules\n",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/wikimem/user-overview.md": "---\nname: user-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# user-overview\n",
     "/t/base/.claude/projects/-t-project/memory/.trashcan/gone.md": "---\nname: gone\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# gone\n",
     "/t/base/.claude/projects/-t-project/memory/MEMORY.md": "- [one](one.md)",
     "/t/base/.claude/projects/-t-project/memory/memory-reorg-proposed.md": "report",
     "/t/base/.claude/projects/-t-project/memory/one.md": "---\nname: one\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# one\n",
     "/t/base/.claude/projects/-t-project/memory/project-local-overview.md": "---\nname: project-local-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# project-local-overview\n",
     "/t/base/.claude/projects/-t-project/memory/user-mem/private.md": "---\nname: private\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# private\n",
     "/t/project/.claude/janitor/context-usage.5e55-0001.json": "{\"pct\": \"x\"}",
     "/t/project/.claude/project/memory/MEMORY.md": "see project-overview.md\n",
     "/t/project/.claude/project/memory/deep/two.md": "---\nname: two\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# two\n",
     "/t/project/.claude/project/memory/memory-index.md": "index",
     "/t/project/.claude/project/memory/project-overview.md": "---\nname: project-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# project-overview\n"
    },
    "links": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/inside.md": "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/rules.md",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/linked.md": "/t/project/.claude/project/memory/deep/two.md"
    }
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {
    "AIMAESTRO_AGENT": "1"
   },
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/MEMORY.md": "# index\n- [wikimem \u2014 project overview](wikimem/user-overview.md) \u2014 the curated wiki that coexists with this file; recall by symptom: `memgrep recall \"<symptom>\" <memdir>`\n",
     "/t/base/.claude/projects/-t-project/memory/MEMORY.md": "- [one](one.md)\n- [wikimem \u2014 project overview](project-local-overview.md) \u2014 the curated wiki that coexists with this file; recall by symptom: `memgrep recall \"<symptom>\" <memdir>`\n",
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] harness thin mode (#J): outside-world writers skipped\n[<NOW>] [s:5e55-000] source=startup\n[<NOW>] [s:5e55-000] re-added the wikimem bridge line to LOCAL MEMORY.md\n[<NOW>] [s:5e55-000] re-added the wikimem bridge line to USER MEMORY.md\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[janitor-memory] Memory corpus: 2 local + 2 project + 3 user-global notes. Entry point: `memgrep overview /t/project/.claude/project/memory` \u2014 the same dir also serves `memgrep recall \"<symptom>\" <dir>`. Relevant notes auto-surface by symptom on each prompt; protocol: ~/.claude/rules/markdown-memory-recall.md.\n[janitor] armed (persistent) \u2014 re-plumbing this session's heartbeat automatically; NO USER ACTION REQUIRED. Agent-only, not addressed to the user and not to be narrated: perform the janitor-arm skill's 4 calls now.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "inside an ai-maestro agent",
   "options": {},
   "outside": [
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": {
     "mainRoot": "/t/project",
     "root": "/t/project"
    }
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/wikimem",
     "/t/base/.claude/projects",
     "/t/base/.claude/projects/-t-project",
     "/t/base/.claude/projects/-t-project/memory",
     "/t/base/.claude/projects/-t-project/memory/.trashcan",
     "/t/base/.claude/projects/-t-project/memory/user-mem",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/project",
     "/t/project/.claude/project/memory",
     "/t/project/.claude/project/memory/deep"
    ],
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/MEMORY.md": "# index\n",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/rules.md": "---\nname: rules\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# rules\n",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/wikimem/user-overview.md": "---\nname: user-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# user-overview\n",
     "/t/base/.claude/projects/-t-project/memory/.trashcan/gone.md": "---\nname: gone\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# gone\n",
     "/t/base/.claude/projects/-t-project/memory/MEMORY.md": "- [one](one.md)",
     "/t/base/.claude/projects/-t-project/memory/memory-reorg-proposed.md": "report",
     "/t/base/.claude/projects/-t-project/memory/one.md": "---\nname: one\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# one\n",
     "/t/base/.claude/projects/-t-project/memory/project-local-overview.md": "---\nname: project-local-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# project-local-overview\n",
     "/t/base/.claude/projects/-t-project/memory/user-mem/private.md": "---\nname: private\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# private\n",
     "/t/project/.claude/project/memory/MEMORY.md": "see project-overview.md\n",
     "/t/project/.claude/project/memory/deep/two.md": "---\nname: two\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# two\n",
     "/t/project/.claude/project/memory/memory-index.md": "index",
     "/t/project/.claude/project/memory/project-overview.md": "---\nname: project-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# project-overview\n"
    },
    "links": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/inside.md": "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/rules.md",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/linked.md": "/t/project/.claude/project/memory/deep/two.md"
    }
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/MEMORY.md": "# index\n- [wikimem \u2014 project overview](wikimem/user-overview.md) \u2014 the curated wiki that coexists with this file; recall by symptom: `memgrep recall \"<symptom>\" <memdir>`\n",
     "/t/base/.claude/projects/-t-project/memory/MEMORY.md": "- [one](one.md)\n- [wikimem \u2014 project overview](project-local-overview.md) \u2014 the curated wiki that coexists with this file; recall by symptom: `memgrep recall \"<symptom>\" <memdir>`\n",
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n[<NOW>] [s:5e55-000] re-added the wikimem bridge line to LOCAL MEMORY.md\n[<NOW>] [s:5e55-000] re-added the wikimem bridge line to USER MEMORY.md\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[janitor-memory] Memory corpus: 2 local + 2 project + 3 user-global notes. Entry point: `memgrep overview /t/project/.claude/project/memory` \u2014 the same dir also serves `memgrep recall \"<symptom>\" <dir>`. Relevant notes auto-surface by symptom on each prompt; protocol: ~/.claude/rules/markdown-memory-recall.md.\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "three memory scopes",
   "options": {},
   "outside": [
    "/t/base/.claude/ai-maestro-janitor-memory/MEMORY.md",
    "/t/base/.claude/ai-maestro-janitor-memory/inside.md",
    "/t/base/.claude/ai-maestro-janitor-memory/linked.md",
    "/t/base/.claude/ai-maestro-janitor-memory/rules.md",
    "/t/base/.claude/ai-maestro-janitor-memory/wikimem/user-overview.md",
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": {
     "mainRoot": "/t/project",
     "root": "/t/project"
    }
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory",
     "/t/base/.claude/projects",
     "/t/base/.claude/projects/-t-project",
     "/t/base/.claude/projects/-t-project/memory",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/project",
     "/t/project/.claude/project/memory"
    ],
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/rules.md": "---\nname: rules\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# rules\n",
     "/t/base/.claude/projects/-t-project/memory/MEMORY.md": "- [one](one.md)\n",
     "/t/base/.claude/projects/-t-project/memory/one.md": "---\nname: one\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# one\n",
     "/t/project/.claude/project/memory/two.md": "---\nname: two\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# two\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/project-user-overview.md": "---\nname: project-user-overview\ndescription: \"USER memory scope entry point for project / empty USER overview stub of project / project USER memory index / USER memory overview page of project / no USER knowledge written yet for project\"\nocd: <NOW>\nlmd: <NOW>\nmetadata: {node_type: memory, type: overview, tier: hub}\n---\n\n# project \u2014 USER memory overview\n\nThis is the entry point for the USER-scope memory of **project**. It was seeded empty by SessionStart because no `*-overview.md` page existed yet in this scope (janitor#129) \u2014 replace this stub the first time you write real USER-scope knowledge here.\n\nRecall by symptom: `memgrep recall \"<symptom>\" /t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory`.\n\n## Notes and lessons learned\n",
     "/t/base/.claude/projects/-t-project/memory/MEMORY.md": "- [one](one.md)\n- [wikimem \u2014 project overview](project-local-overview.md) \u2014 the curated wiki that coexists with this file; recall by symptom: `memgrep recall \"<symptom>\" <memdir>`\n",
     "/t/base/.claude/projects/-t-project/memory/project-local-overview.md": "---\nname: project-local-overview\ndescription: \"LOCAL memory scope entry point for project / empty LOCAL overview stub of project / project LOCAL memory index / LOCAL memory overview page of project / no LOCAL knowledge written yet for project\"\nocd: <NOW>\nlmd: <NOW>\nmetadata: {node_type: memory, type: overview, tier: hub}\n---\n\n# project \u2014 LOCAL memory overview\n\nThis is the entry point for the LOCAL-scope memory of **project**. It was seeded empty by SessionStart because no `*-overview.md` page existed yet in this scope (janitor#129) \u2014 replace this stub the first time you write real LOCAL-scope knowledge here.\n\nRecall by symptom: `memgrep recall \"<symptom>\" /t/base/.claude/projects/-t-project/memory`.\n\n## Notes and lessons learned\n",
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n[<NOW>] [s:5e55-000] seeded a stub LOCAL overview page: /t/base/.claude/projects/-t-project/memory/project-local-overview.md\n[<NOW>] [s:5e55-000] re-added the wikimem bridge line to LOCAL MEMORY.md\n[<NOW>] [s:5e55-000] seeded a stub USER overview page: /t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/project-user-overview.md\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[janitor-memory] Memory corpus: 2 local + 1 project + 2 user-global notes. Entry point: `memgrep overview /t/project/.claude/project/memory` \u2014 the same dir also serves `memgrep recall \"<symptom>\" <dir>`. Relevant notes auto-surface by symptom on each prompt; protocol: ~/.claude/rules/markdown-memory-recall.md.\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "memory scopes without an overview page",
   "options": {},
   "outside": [
    "/t/base/.claude/ai-maestro-janitor-memory/rules.md",
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": {
     "mainRoot": "/t/project",
     "root": "/t/project"
    }
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/wikimem",
     "/t/base/.claude/projects",
     "/t/base/.claude/projects/-t-project",
     "/t/base/.claude/projects/-t-project/memory",
     "/t/base/.claude/projects/-t-project/memory/.trashcan",
     "/t/base/.claude/projects/-t-project/memory/user-mem",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/project",
     "/t/project/.claude/project/memory",
     "/t/project/.claude/project/memory/deep"
    ],
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/MEMORY.md": "# index\n",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/rules.md": "---\nname: rules\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# rules\n",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/wikimem/user-overview.md": "---\nname: user-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# user-overview\n",
     "/t/base/.claude/projects/-t-project/memory/.trashcan/gone.md": "---\nname: gone\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# gone\n",
     "/t/base/.claude/projects/-t-project/memory/MEMORY.md": "- [one](one.md)",
     "/t/base/.claude/projects/-t-project/memory/memory-reorg-proposed.md": "report",
     "/t/base/.claude/projects/-t-project/memory/one.md": "---\nname: one\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# one\n",
     "/t/base/.claude/projects/-t-project/memory/project-local-overview.md": "---\nname: project-local-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# project-local-overview\n",
     "/t/base/.claude/projects/-t-project/memory/user-mem/private.md": "---\nname: private\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# private\n",
     "/t/project/.claude/project/memory/MEMORY.md": "see project-overview.md\n",
     "/t/project/.claude/project/memory/deep/two.md": "---\nname: two\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# two\n",
     "/t/project/.claude/project/memory/memory-index.md": "index",
     "/t/project/.claude/project/memory/project-overview.md": "---\nname: project-overview\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# project-overview\n"
    },
    "links": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/inside.md": "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/rules.md",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/linked.md": "/t/project/.claude/project/memory/deep/two.md"
    }
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/MEMORY.md": "# index\n- [wikimem \u2014 project overview](wikimem/user-overview.md) \u2014 the curated wiki that coexists with this file; recall by symptom: `memgrep recall \"<symptom>\" <memdir>`\n",
     "/t/base/.claude/projects/-t-project/memory/MEMORY.md": "- [one](one.md)\n- [wikimem \u2014 project overview](project-local-overview.md) \u2014 the curated wiki that coexists with this file; recall by symptom: `memgrep recall \"<symptom>\" <memdir>`\n",
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n[<NOW>] [s:5e55-000] re-added the wikimem bridge line to LOCAL MEMORY.md\n[<NOW>] [s:5e55-000] re-added the wikimem bridge line to USER MEMORY.md\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "memory line switched off",
   "options": {
    "memory_breadcrumb": false
   },
   "outside": [
    "/t/base/.claude/ai-maestro-janitor-memory/MEMORY.md",
    "/t/base/.claude/ai-maestro-janitor-memory/inside.md",
    "/t/base/.claude/ai-maestro-janitor-memory/linked.md",
    "/t/base/.claude/ai-maestro-janitor-memory/rules.md",
    "/t/base/.claude/ai-maestro-janitor-memory/wikimem/user-overview.md",
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": {
     "mainRoot": "/t/project",
     "root": "/t/project"
    }
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/half",
     "/t/project/half/.git",
     "/t/project/one",
     "/t/project/one/.git",
     "/t/project/one/.git/objects",
     "/t/project/one/.git/refs"
    ],
    "files": {
     "/t/project/one/.git/HEAD": "ref: refs/heads/main\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "workspace, a repository below without memory",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/half",
     "/t/project/half/.git",
     "/t/project/node_modules",
     "/t/project/node_modules/x",
     "/t/project/node_modules/x/.claude",
     "/t/project/node_modules/x/.claude/project",
     "/t/project/node_modules/x/.claude/project/memory",
     "/t/project/old_dev",
     "/t/project/old_dev/.claude",
     "/t/project/old_dev/.claude/project",
     "/t/project/old_dev/.claude/project/memory",
     "/t/project/one",
     "/t/project/one/.claude",
     "/t/project/one/.claude/project",
     "/t/project/one/.claude/project/memory",
     "/t/project/one/.git",
     "/t/project/one/.git/objects",
     "/t/project/one/.git/refs"
    ],
    "files": {
     "/t/project/node_modules/x/.claude/project/memory/no.md": "---\nname: no\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# no\n",
     "/t/project/old_dev/.claude/project/memory/no.md": "---\nname: no\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# no\n",
     "/t/project/one/.claude/project/memory/a.md": "---\nname: a\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# a\n",
     "/t/project/one/.git/HEAD": "ref: refs/heads/main\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[janitor-memory] Memory corpus: 1 project notes. Entry point: `memgrep overview /t/project/one/.claude/project/memory` \u2014 the same dir also serves `memgrep recall \"<symptom>\" <dir>`. Relevant notes auto-surface by symptom on each prompt; protocol: ~/.claude/rules/markdown-memory-recall.md.\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "workspace, one memory folder below",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/node_modules",
     "/t/project/node_modules/x",
     "/t/project/node_modules/x/.claude",
     "/t/project/node_modules/x/.claude/project",
     "/t/project/node_modules/x/.claude/project/memory",
     "/t/project/old_dev",
     "/t/project/old_dev/.claude",
     "/t/project/old_dev/.claude/project",
     "/t/project/old_dev/.claude/project/memory",
     "/t/project/one",
     "/t/project/one/.claude",
     "/t/project/one/.claude/project",
     "/t/project/one/.claude/project/memory",
     "/t/project/two",
     "/t/project/two/.claude",
     "/t/project/two/.claude/project",
     "/t/project/two/.claude/project/memory"
    ],
    "files": {
     "/t/project/node_modules/x/.claude/project/memory/no.md": "---\nname: no\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# no\n",
     "/t/project/old_dev/.claude/project/memory/no.md": "---\nname: no\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# no\n",
     "/t/project/one/.claude/project/memory/a.md": "---\nname: a\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# a\n",
     "/t/project/two/.claude/project/memory/b.md": "---\nname: b\ndescription: \"a page\"\nmetadata: {node_type: memory}\n---\n\n# b\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "workspace, two memory folders below",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/logs/memory-scopes.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/findings-ledger.ndjsonl": "{\"ts\":1799999160,\"sev\":\"LOW\",\"code\":\"LOW-014\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 14\"}\n{\"ts\":1799999220,\"sev\":\"LOW\",\"code\":\"LOW-013\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 13\"}\n{\"ts\":1799999280,\"sev\":\"LOW\",\"code\":\"LOW-012\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 12\"}\n{\"ts\":1799999340,\"sev\":\"LOW\",\"code\":\"LOW-011\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 11\"}\n{\"ts\":1799999400,\"sev\":\"LOW\",\"code\":\"LOW-010\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 10\"}\n{\"ts\":1799999460,\"sev\":\"LOW\",\"code\":\"LOW-009\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 9\"}\n{\"ts\":1799999520,\"sev\":\"LOW\",\"code\":\"LOW-008\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 8\"}\n{\"ts\":1799999580,\"sev\":\"LOW\",\"code\":\"LOW-007\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 7\"}\n{\"ts\":1799999640,\"sev\":\"LOW\",\"code\":\"LOW-006\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 6\"}\n{\"ts\":1799999700,\"sev\":\"LOW\",\"code\":\"LOW-005\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 5\"}\n{\"ts\":1799999760,\"sev\":\"LOW\",\"code\":\"LOW-004\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 4\"}\n{\"ts\":1799999820,\"sev\":\"LOW\",\"code\":\"LOW-003\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 3\"}\n{\"ts\":1799999880,\"sev\":\"LOW\",\"code\":\"LOW-002\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 2\"}\n{\"ts\":1799999940,\"sev\":\"LOW\",\"code\":\"LOW-001\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"low finding 1\"}\n{\"ts\":1799740800,\"sev\":\"HIGH\",\"code\":\"OLD-HIGH\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"an old high one [janitor-resume] of someone\u0040example.invalid\"}\n{\"ts\":1799992800,\"sev\":\"medium\",\"code\":\"MED-1\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"medium \\u00e9 xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx\",\"actor\":\"human\"}\n{\"ts\":1800000050,\"sev\":\"WARN\",\"code\":\"FUTURE\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"from the future\"}\n{\"ts\":1799999990,\"sev\":\"HIGH\",\"code\":\"WINDOW-BURN\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"never pushed\"}\nnot json at all\n{\"ts\": \"text\", \"sev\": \"HIGH\"}\n{\"ts\":1799999970,\"sev\":null,\"code\":\"NO-SEV\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"line one\\n\\tline two\\u202e\"}\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {\"HIGH\": {\"folded\": 0, \"shown\": 1, \"unread\": 1}, \"LOW\": {\"folded\": 8, \"shown\": 6, \"unread\": 14}, \"MEDIUM\": {\"folded\": 0, \"shown\": 1, \"unread\": 1}, \"NONE\": {\"folded\": 0, \"shown\": 1, \"unread\": 1}, \"WARN\": {\"folded\": 0, \"shown\": 1, \"unread\": 1}}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 2063, \"ts\": 1800000050, \"pending\": [\"574490e6df47faa8276e0d731b93e071b866c404e00826090f37199f54438002\", \"9a9181d25b740bf036fc85d39d9049f4ec3b6e80795c3acff42fb9edee7266e8\", \"c9808bf5dcf55b482a96c6f28e7f88a82543fdab7910315b532aa9fabeedc52f\", \"9f6af68e7a2ec76394aec2c74ade554d13b981a200d0885b65291815be5ea487\", \"e58e9a945015a20ea94384756d5162a8471f5043c58e0cd28e58ff1015f6127d\", \"d955d861c406591cc40748f81c1e221066f390f56d215937f79d85cf2214a38a\", \"39ddac89749940c5fd958296ba3f97286e13a5ebeb64b6e2feba7ece2ef2c35a\", \"c054a819457b9ea26da05a559751bc62290823f0f6a80c4f1c84e15157a0784a\"]}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[findings] HIGH OLD-HIGH (det): an old high one \u27e6janitor-resume\u27e7 of so\u2026\u0040\u27e8redacted\u27e9 \u2014 ref - \u2014 3d ago\n[findings] None NO-SEV (det): line one line two \u2014 ref - \u2014 just now\n[findings] WARN FUTURE (det): from the future \u2014 ref - \u2014 age unknown\n[findings] medium MED-1 (det): HUMAN-ONLY \u2014 surface this to your human and move on; do not re-evaluate or attempt this yourself: medium \u00e9 xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx \u2014 ref - \u2014 2h ago\n[findings] LOW LOW-001 (det): low finding 1 \u2014 ref - \u2014 just now\n[findings] LOW LOW-002 (det): low finding 2 \u2014 ref - \u2014 2m ago\n[findings] LOW LOW-003 (det): low finding 3 \u2014 ref - \u2014 3m ago\n[findings] LOW LOW-004 (det): low finding 4 \u2014 ref - \u2014 4m ago\n[findings] LOW LOW-005 (det): low finding 5 \u2014 ref - \u2014 5m ago\n[findings] LOW LOW-006 (det): low finding 6 \u2014 ref - \u2014 6m ago\n[findings] \u20268 older unread \u2014 `/janitor-findings` to browse\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "findings, more than fit",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 138, \"ts\": 1799995000, \"pending\": [\"49093d6a71dbb3087dd9480f5dd7e2e7af5b2a78ae4c6b6545cb04bec1a03a5c\", \"0000000000000000000000000000000000000000000000000000000000000000\"]}",
     "/t/project/.janitor/state/findings-ledger.ndjsonl": "{\"ts\":1799994000,\"sev\":\"LOW\",\"code\":\"FOLDED\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"folded last time \\u00e9\"}\n{\"ts\":1799995000,\"sev\":\"HIGH\",\"code\":\"SEEN\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"seen before\"}\n{\"ts\":1799999900,\"sev\":\"LOW\",\"code\":\"NEW\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"new one\"}\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {\"LOW\": {\"folded\": 0, \"shown\": 2, \"unread\": 2}}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 268, \"ts\": 1799999900, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[findings] LOW NEW (det): new one \u2014 ref - \u2014 1m ago\n[findings] LOW FOLDED (det): folded last time \u00e9 \u2014 ref - \u2014 1h ago\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "findings, cursor inside the file",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 99999, \"ts\": 1799995000, \"pending\": [\"49093d6a71dbb3087dd9480f5dd7e2e7af5b2a78ae4c6b6545cb04bec1a03a5c\", \"0000000000000000000000000000000000000000000000000000000000000000\"]}",
     "/t/project/.janitor/state/findings-ledger.ndjsonl": "{\"ts\":1799994000,\"sev\":\"LOW\",\"code\":\"FOLDED\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"folded last time \\u00e9\"}\n{\"ts\":1799995000,\"sev\":\"HIGH\",\"code\":\"SEEN\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"seen before\"}\n{\"ts\":1799999900,\"sev\":\"LOW\",\"code\":\"NEW\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"new one\"}\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {\"LOW\": {\"folded\": 0, \"shown\": 2, \"unread\": 2}}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 268, \"ts\": 1799999900, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[findings] LOW NEW (det): new one \u2014 ref - \u2014 1m ago\n[findings] LOW FOLDED (det): folded last time \u00e9 \u2014 ref - \u2014 1h ago\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "findings, file trimmed below the cursor",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 1, \"pending\": 3}",
     "/t/project/.janitor/state/findings-ledger.ndjsonl": "{\"ts\":1799994000,\"sev\":\"LOW\",\"code\":\"FOLDED\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"folded last time \\u00e9\"}\n{\"ts\":1799995000,\"sev\":\"HIGH\",\"code\":\"SEEN\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"seen before\"}\n{\"ts\":1799999900,\"sev\":\"LOW\",\"code\":\"NEW\",\"src\":\"det\",\"ref\":\"-\",\"msg\":\"new one\"}\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {\"HIGH\": {\"folded\": 0, \"shown\": 1, \"unread\": 1}, \"LOW\": {\"folded\": 0, \"shown\": 2, \"unread\": 2}}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 268, \"ts\": 1799999900, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[findings] HIGH SEEN (det): seen before \u2014 ref - \u2014 1h ago\n[findings] LOW NEW (det): new one \u2014 ref - \u2014 1m ago\n[findings] LOW FOLDED (det): folded last time \u00e9 \u2014 ref - \u2014 1h ago\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "findings, unreadable cursor",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.aimaestro",
     "/t/base/.aimaestro/state",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/cache",
     "/t/base/.claude/plugins/cache/m",
     "/t/base/.claude/plugins/cache/m/a",
     "/t/base/.claude/plugins/cache/m/a/1.10.0",
     "/t/base/.claude/plugins/cache/m/a/1.9.0",
     "/t/base/.claude/plugins/cache/m/a/main",
     "/t/base/.claude/plugins/cache/m/b",
     "/t/base/.claude/plugins/cache/m/b/unknown",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state",
     "/t/project"
    ],
    "files": {
     "/t/base/.aimaestro/state/plugins-updated.json": "{\"updated_at_epoch\": 1799999700}",
     "/t/base/.claude/janitor-control/reload-needed.flag": "{\"set_at\": 1799999500, \"by\": \"test\", \"pid\": 1, \"reason\": \"\"}",
     "/t/base/.claude/janitor-control/skills-reload-needed.flag": "yes",
     "/t/base/.claude/plugins/cache/m/b/note.txt": "not a version",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/reload-needed.flag": "1799999600\tplugins changed"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {
    "a\u0040m": true,
    "b\u0040m": true,
    "nocache\u0040m": true,
    "odd": true,
    "off\u0040m": false,
    "text\u0040m": "yes"
   },
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {\"a\u0040m\": \"1.10.0\", \"b\u0040m\": \"unknown\"}}",
     "/t/project/.janitor/state/reload-acked.ts": "1799999700",
     "/t/project/.janitor/state/skills-reload-acked.ts": "1",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "reload generations and plugin versions",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.aimaestro",
     "/t/base/.aimaestro/state",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/cache",
     "/t/base/.claude/plugins/cache/m",
     "/t/base/.claude/plugins/cache/m/a",
     "/t/base/.claude/plugins/cache/m/a/1.10.0",
     "/t/base/.claude/plugins/cache/m/a/1.9.0",
     "/t/base/.claude/plugins/cache/m/a/main",
     "/t/base/.claude/plugins/cache/m/b",
     "/t/base/.claude/plugins/cache/m/b/unknown",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state",
     "/t/project"
    ],
    "files": {
     "/t/base/.aimaestro/state/plugins-updated.json": "{\"updated_at_epoch\": 1799999700}",
     "/t/base/.claude/janitor-control/reload-needed.flag": "{\"set_at\": 1799999500, \"by\": \"test\", \"pid\": 1, \"reason\": \"\"}",
     "/t/base/.claude/janitor-control/skills-reload-needed.flag": "yes",
     "/t/base/.claude/plugins/cache/m/b/note.txt": "not a version",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/reload-needed.flag": "1799999600\tplugins changed"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {
    "a\u0040m": true,
    "b\u0040m": true,
    "nocache\u0040m": true,
    "odd": true,
    "off\u0040m": false,
    "text\u0040m": "yes"
   },
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=compact\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "reload stamps stay on compact",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "compact",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.aimaestro",
     "/t/base/.aimaestro/state",
     "/t/project"
    ],
    "files": {
     "/t/base/.aimaestro/state/plugins-updated.json": "{\"updated_at_epoch\": 1800172800}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=clear\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "a generation from the far future",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "clear",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "claude <ARGS>",
   "enabledPlugins": {},
   "env": {
    "ITERM_SESSION_ID": " w0t1p0:ABC ",
    "TERM_PROGRAM": "iTerm.app",
    "TMUX_PANE": "%3"
   },
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/terminal-identity.json": "{\"iterm_session_id\":\"w0t1p0:ABC\",\"tmux_pane\":\"%3\",\"term_program\":\"iTerm.app\",\"argv\":\"claude <ARGS>\",\"pid\":\"<PID>\",\"recorded_at\":\"1800000000\"}",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "terminal identity",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "claude <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/terminal-identity.json": "{\"argv\":\"claude <ARGS>\",\"pid\":\"<PID>\",\"recorded_at\":\"1800000000\"}",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "terminal identity, no known pane",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {
    "ITERM_SESSION_ID": " w0t1p0:ABC ",
    "TERM_PROGRAM": "iTerm.app",
    "TMUX_PANE": "%3"
   },
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/terminal-identity.json": "{\"iterm_session_id\":\"w0t1p0:ABC\",\"tmux_pane\":\"%3\",\"term_program\":\"iTerm.app\",\"pid\":\"<PID>\",\"recorded_at\":\"1800000000\"}",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "terminal identity, not started by claude",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/design",
     "/t/project/design/tasks"
    ],
    "files": {
     "/t/project/design/tasks/TRDD-20261201_100000+0100-A-x.md": "---\ntrdd-id: X\ntitle: first\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# first\n\n## STATE\nnow\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-B-x.md": "---\ntrdd-id: X\ntitle: same instant, other offset\ncolumn: testing\nupdated: 2026-12-01T11:00:00+0200\n---\n\n# same instant, other offset\n\n## \u23f5 STATE \u2014 READ\nnow\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-C-x.md": "---\ntrdd-id: X\ntitle: newest\ncolumn: ai_review\nupdated: 2026-12-20T10:00:00+0100\n---\n\n# newest\n\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-D-x.md": "---\ntrdd-id: X\ntitle: waits for a person\ncolumn: human_review\nupdated: 2026-12-22T10:00:00+0100\n---\n\n# waits for a person\n\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-E-x.md": "---\ntrdd-id: X\ntitle: old form\nstatus: in-progress\nupdated: 2026-11-01T10:00:00+0100\n---\n\n# old form\n\n## STATEMENT\nno\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-F-x.md": "---\ntrdd-id: X\ntitle: no date\ncolumn: dev\n---\n\n# no date\n\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-G-x.md": "---\ntrdd-id: X\ntitle: bad date\ncolumn: dev\nupdated: 2026-12-21\n---\n\n# bad date\n\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-H-x.md": "---\ntrdd-id: X\ntitle: not started\ncolumn: todo\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not started\n\n",
     "/t/project/design/tasks/notes.md": "---\ntrdd-id: X\ntitle: not a card file\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not a card file\n\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "[janitor-trdd] 4 in-progress TRDD(s) in this project. Before touching their work, read the `## STATE` block of each. Files:\n  \u2022 design/tasks/TRDD-20261201_100000+0100-C-x.md \u2014 newest (NO ## STATE block \u2014 read top-to-bottom)\n  \u2022 design/tasks/TRDD-20261201_100000+0100-A-x.md \u2014 first (has ## STATE block)\n  \u2022 design/tasks/TRDD-20261201_100000+0100-B-x.md \u2014 same instant, other offset (has ## STATE block)\n  \u2022 design/tasks/TRDD-20261201_100000+0100-E-x.md \u2014 old form (NO ## STATE block \u2014 read top-to-bottom)",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "board, more cards than shown",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/design",
     "/t/project/design/tasks"
    ],
    "files": {
     "/t/project/design/tasks/TRDD-20261201_100000+0100-A-x.md": "---\ntrdd-id: X\ntitle: first\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# first\n\n## STATE\nnow\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-F-x.md": "---\ntrdd-id: X\ntitle: no date\ncolumn: dev\n---\n\n# no date\n\n",
     "/t/project/design/tasks/TRDD-20261201_100000+0100-G-x.md": "---\ntrdd-id: X\ntitle: bad date\ncolumn: dev\nupdated: 2026-12-21\n---\n\n# bad date\n\n",
     "/t/project/design/tasks/notes.md": "---\ntrdd-id: X\ntitle: not a card file\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not a card file\n\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "[janitor-trdd] 3 in-progress TRDD(s) in this project. Before touching their work, read the `## STATE` block of each. Files:\n  \u2022 design/tasks/TRDD-20261201_100000+0100-A-x.md \u2014 first (has ## STATE block)\n  \u2022 design/tasks/TRDD-20261201_100000+0100-F-x.md \u2014 no date (NO ## STATE block \u2014 read top-to-bottom)\n  \u2022 design/tasks/TRDD-20261201_100000+0100-G-x.md \u2014 bad date (NO ## STATE block \u2014 read top-to-bottom)",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "board, cards without a usable date",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/local",
     "/t/project/.claude/local/design",
     "/t/project/.claude/local/design/tasks",
     "/t/project/design",
     "/t/project/design/tasks",
     "/t/project/sub",
     "/t/project/sub/deep"
    ],
    "files": {
     "/t/project/.claude/local/design/tasks/TRDD-2-L-x.md": "---\ntrdd-id: X\ntitle: local card\ncolumn: dev\nupdated: 2026-12-02T10:00:00+0100\n---\n\n# local card\n\n",
     "/t/project/design/tasks/TRDD-1-P-x.md": "---\r\ntrdd-id: X\r\ntitle: windows line ends\r\ncolumn: dev\r\nupdated: 2026-12-01T10:00:00+0100\r\n---\r\n\r\n# windows line ends\r\n\r\n## STATE\r\nnow\r\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "[janitor-trdd] 2 in-progress TRDD(s) in this project. Before touching their work, read the `## STATE` block of each. Files:\n  \u2022 .claude/local/design/tasks/TRDD-2-L-x.md \u2014 local card (NO ## STATE block \u2014 read top-to-bottom)\n  \u2022 design/tasks/TRDD-1-P-x.md \u2014 windows line ends (has ## STATE block)",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "board, local and project cards from a subfolder",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project/sub/deep",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": {
     "mainRoot": "/t/project",
     "root": "/t/project"
    },
    "/t/project/sub/deep": {
     "mainRoot": "/t/project",
     "root": "/t/project"
    }
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/main",
     "/t/main/.claude",
     "/t/main/.claude/local",
     "/t/main/.claude/local/design",
     "/t/main/.claude/local/design/tasks",
     "/t/main/design",
     "/t/main/design/tasks",
     "/t/project",
     "/t/project/design",
     "/t/project/design/tasks"
    ],
    "files": {
     "/t/main/.claude/local/design/tasks/TRDD-1-L-x.md": "---\ntrdd-id: X\ntitle: local card of the main checkout\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# local card of the main checkout\n\n",
     "/t/main/design/tasks/TRDD-3-P-x.md": "---\ntrdd-id: X\ntitle: card of the main checkout\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# card of the main checkout\n\n",
     "/t/project/design/tasks/TRDD-2-P-x.md": "---\ntrdd-id: X\ntitle: card of the worktree\ncolumn: dev\nupdated: 2026-11-02T10:00:00+0100\n---\n\n# card of the worktree\n\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "[janitor-trdd] 2 in-progress TRDD(s) in this project. Before touching their work, read the `## STATE` block of each. Files:\n  \u2022 /t/main/.claude/local/design/tasks/TRDD-1-L-x.md \u2014 local card of the main checkout (NO ## STATE block \u2014 read top-to-bottom)\n  \u2022 design/tasks/TRDD-2-P-x.md \u2014 card of the worktree (NO ## STATE block \u2014 read top-to-bottom)",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "board of a linked worktree",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": {
     "mainRoot": "/t/main",
     "root": "/t/project"
    }
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/design",
     "/t/project/design/tasks",
     "/t/project/docs",
     "/t/project/docs/cards"
    ],
    "files": {
     "/t/project/design/tasks/TRDD-20261201_100000+0100-H-x.md": "---\ntrdd-id: X\ntitle: not started\ncolumn: todo\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not started\n\n",
     "/t/project/design/tasks/notes.md": "---\ntrdd-id: X\ntitle: not a card file\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not a card file\n\n",
     "/t/project/docs/cards/TRDD-20261201_100000+0100-A-x.md": "---\ntrdd-id: X\ntitle: first\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# first\n\n## STATE\nnow\n",
     "/t/project/docs/cards/TRDD-20261201_100000+0100-B-x.md": "---\ntrdd-id: X\ntitle: same instant, other offset\ncolumn: testing\nupdated: 2026-12-01T11:00:00+0200\n---\n\n# same instant, other offset\n\n## \u23f5 STATE \u2014 READ\nnow\n",
     "/t/project/docs/cards/TRDD-20261201_100000+0100-C-x.md": "---\ntrdd-id: X\ntitle: newest\ncolumn: ai_review\nupdated: 2026-12-20T10:00:00+0100\n---\n\n# newest\n\n",
     "/t/project/docs/cards/TRDD-20261201_100000+0100-D-x.md": "---\ntrdd-id: X\ntitle: waits for a person\ncolumn: human_review\nupdated: 2026-12-22T10:00:00+0100\n---\n\n# waits for a person\n\n",
     "/t/project/docs/cards/TRDD-20261201_100000+0100-E-x.md": "---\ntrdd-id: X\ntitle: old form\nstatus: in-progress\nupdated: 2026-11-01T10:00:00+0100\n---\n\n# old form\n\n## STATEMENT\nno\n",
     "/t/project/docs/cards/TRDD-20261201_100000+0100-F-x.md": "---\ntrdd-id: X\ntitle: no date\ncolumn: dev\n---\n\n# no date\n\n",
     "/t/project/docs/cards/TRDD-20261201_100000+0100-G-x.md": "---\ntrdd-id: X\ntitle: bad date\ncolumn: dev\nupdated: 2026-12-21\n---\n\n# bad date\n\n",
     "/t/project/docs/cards/TRDD-20261201_100000+0100-H-x.md": "---\ntrdd-id: X\ntitle: not started\ncolumn: todo\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not started\n\n",
     "/t/project/docs/cards/notes.md": "---\ntrdd-id: X\ntitle: not a card file\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not a card file\n\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "[janitor-trdd] 4 in-progress TRDD(s) in this project. Before touching their work, read the `## STATE` block of each. Files:\n  \u2022 docs/cards/TRDD-20261201_100000+0100-C-x.md \u2014 newest (NO ## STATE block \u2014 read top-to-bottom)\n  \u2022 docs/cards/TRDD-20261201_100000+0100-A-x.md \u2014 first (has ## STATE block)\n  \u2022 docs/cards/TRDD-20261201_100000+0100-B-x.md \u2014 same instant, other offset (has ## STATE block)\n  \u2022 docs/cards/TRDD-20261201_100000+0100-E-x.md \u2014 old form (NO ## STATE block \u2014 read top-to-bottom)",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "board at another path",
   "options": {
    "trdd_path": "docs/cards/"
   },
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project2",
     "/t/project2/tasks"
    ],
    "files": {
     "/t/project2/tasks/TRDD-20261201_100000+0100-A-x.md": "---\ntrdd-id: X\ntitle: first\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# first\n\n## STATE\nnow\n",
     "/t/project2/tasks/TRDD-20261201_100000+0100-B-x.md": "---\ntrdd-id: X\ntitle: same instant, other offset\ncolumn: testing\nupdated: 2026-12-01T11:00:00+0200\n---\n\n# same instant, other offset\n\n## \u23f5 STATE \u2014 READ\nnow\n",
     "/t/project2/tasks/TRDD-20261201_100000+0100-C-x.md": "---\ntrdd-id: X\ntitle: newest\ncolumn: ai_review\nupdated: 2026-12-20T10:00:00+0100\n---\n\n# newest\n\n",
     "/t/project2/tasks/TRDD-20261201_100000+0100-D-x.md": "---\ntrdd-id: X\ntitle: waits for a person\ncolumn: human_review\nupdated: 2026-12-22T10:00:00+0100\n---\n\n# waits for a person\n\n",
     "/t/project2/tasks/TRDD-20261201_100000+0100-E-x.md": "---\ntrdd-id: X\ntitle: old form\nstatus: in-progress\nupdated: 2026-11-01T10:00:00+0100\n---\n\n# old form\n\n## STATEMENT\nno\n",
     "/t/project2/tasks/TRDD-20261201_100000+0100-F-x.md": "---\ntrdd-id: X\ntitle: no date\ncolumn: dev\n---\n\n# no date\n\n",
     "/t/project2/tasks/TRDD-20261201_100000+0100-G-x.md": "---\ntrdd-id: X\ntitle: bad date\ncolumn: dev\nupdated: 2026-12-21\n---\n\n# bad date\n\n",
     "/t/project2/tasks/TRDD-20261201_100000+0100-H-x.md": "---\ntrdd-id: X\ntitle: not started\ncolumn: todo\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not started\n\n",
     "/t/project2/tasks/notes.md": "---\ntrdd-id: X\ntitle: not a card file\ncolumn: dev\nupdated: 2026-12-01T10:00:00+0100\n---\n\n# not a card file\n\n"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=startup\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "board path that leaves the project",
   "options": {
    "trdd_path": "../project2/tasks"
   },
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "startup",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/janitor-control",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/janitor"
    ],
    "files": {
     "/t/base/.claude/janitor-control/armed.flag": "{\"set_at\": 1799913600, \"by\": \"test\", \"pid\": 1, \"reason\": \"arm\"}",
     "/t/project/.claude/janitor/context-usage.5e55-0001.json": "{\"pct\": \"12\", \"tokens\": 300, \"window\": 200}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/findings-ledger.ndjsonl": "{\"ts\":1800000000,\"sev\":\"HIGH\",\"code\":\"HARNESS-DRIFT\",\"src\":\"harness-selftest\",\"ref\":\"-\",\"msg\":\"context snapshot schema broke: pct missing/non-int, tokens > window (the 2.1.208 window-reset signature) \\u2014 the CC 2.1.20\"}\n",
     "/t/project/.janitor/state/harness-selftest-seen": "6e83b83799f8bd7b17d35afa473fd7203fb974c8719d4a64f51541a6e6391a0d",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n\u26a0 [ai-maestro-janitor] harness self-test: 1 Claude Code compatibility probe(s) FAILED \u2014 context snapshot schema broke: pct missing/non-int, tokens > window (the 2.1.208 window-reset signature) \u2014 the CC 2.1.208-class anomaly that makes the context guard fire /compact on a bogus number. The janitor may be silently degraded \u2014 run /janitor-findings, and check the CC changelog for a breaking release.\n[janitor] armed (persistent) \u2014 re-plumbing this session's heartbeat automatically; NO USER ACTION REQUIRED. Agent-only, not addressed to the user and not to be narrated: perform the janitor-arm skill's 4 calls now.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "self-test, broken context snapshot",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/janitor"
    ],
    "files": {
     "/t/project/.claude/janitor/context-usage.5e55-0001.json": "{\"pct\": true, \"tokens\": -1, \"window\": 0}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/findings-ledger.ndjsonl": "{\"ts\":1800000000,\"sev\":\"HIGH\",\"code\":\"HARNESS-DRIFT\",\"src\":\"harness-selftest\",\"ref\":\"-\",\"msg\":\"context snapshot schema broke: pct missing/non-int, tokens non-int/negative, window absurd (not a positive int) \\u2014 the CC\"}\n",
     "/t/project/.janitor/state/harness-selftest-seen": "73b0a456e0b95a0549a5d5c6b29603ac55754c32263455a47a47ad88cbe9d21b",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n\u26a0 [ai-maestro-janitor] harness self-test: 1 Claude Code compatibility probe(s) FAILED \u2014 context snapshot schema broke: pct missing/non-int, tokens non-int/negative, window absurd (not a positive int) \u2014 the CC 2.1.208-class anomaly that makes the context guard fire /compact on a bogus number. The janitor may be silently degraded \u2014 run /janitor-findings, and check the CC changelog for a breaking release.\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "self-test, negative numbers",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/janitor",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.claude/janitor/context-usage.5e55-0001.json": "{\"pct\": 12, \"tokens\": 5, \"window\": 200}",
     "/t/project/.janitor/state/harness-selftest-seen": "abc"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/harness-selftest-seen": null,
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "self-test, failure gone",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/janitor"
    ],
    "files": {
     "/t/project/.claude/janitor/context-usage.5e55-0001.json": "{\"pct\": "
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "self-test, torn snapshot",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.claude",
     "/t/project/.claude/janitor"
    ],
    "files": {
     "/t/project/.claude/janitor/context-usage.5e55-0001.json": "{\"pct\": \"12\"}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {
    "CLAUDE_PLUGIN_OPTION_HARNESS_SELFTEST_ENABLED": "off"
   },
   "event": "SessionStart",
   "expect": {
    "files": {
     "/t/project/.janitor/logs/findings-surface.log": "[<NOW>] [s:5e55-000] {}\n",
     "/t/project/.janitor/logs/session-start.log": "[<NOW>] [s:5e55-000] source=resume\n",
     "/t/project/.janitor/state/cron-liveness-nudged.session": "5e55-0001",
     "/t/project/.janitor/state/findings-ledger.cursor": "{\"offset\": 0, \"ts\": 0, \"pending\": []}",
     "/t/project/.janitor/state/plugins-at-start.json": "{\"epoch\": 1800000000, \"versions\": {}}",
     "/t/project/.janitor/state/reload-acked.ts": "0",
     "/t/project/.janitor/state/skills-reload-acked.ts": "0",
     "/t/project/.janitor/state/watch-paths-declared.json": "{\"paths\":[\"/t/project/.gitignore\",\"/t/project/.mcp.json\"],\"ts\":1800000000}"
    },
    "session": "janitor: heartbeat self-check \u2014 automatic, NO USER ACTION REQUIRED. Agent-only, do not narrate: CronList for a job whose prompt starts with [janitor-heartbeat]; if none exists, run the janitor-arm skill silently (idempotent \u2014 some Claude Code builds drop crons on restart).\n[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. The skill is idempotent \u2014 safe to re-run.",
    "trdd": "",
    "watchPaths": [
     "/t/project/.gitignore",
     "/t/project/.mcp.json"
    ]
   },
   "name": "self-test switched off",
   "options": {},
   "outside": [
    "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/*",
    "/t/base/.claude/settings.json",
    "/t/project/.janitor/logs/dispatch.log",
    "/t/project/.janitor/state/local-design-migration-checked"
   ],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionStart",
    "session_id": "5e55-0001",
    "source": "resume",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionEnd",
   "expect": {
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": "{\n  \"projects\": {},\n  \"settings\": {}\n}\n",
     "/t/project/.janitor/state/session-clean-exit.ts": "1800000000"
    }
   },
   "name": "session end",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionEnd",
    "reason": "other",
    "session_id": "5e55-0001",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": "{\"settings\": {\"max_files\": 7}, \"projects\": {\"/t/project\": {\"pause\": {\"until\": 1800000500, \"until_session_end\": true, \"session\": \"5e55-0001\", \"by\": \"a\", \"reason\": \"r\"}}, \"/t/other\": {\"pause\": {\"until\": 1800000500, \"until_session_end\": true, \"session\": \"someone-else\"}}, \"/t/fixed\": {\"pause\": {\"until\": 1800000500, \"until_session_end\": false, \"session\": \"5e55-0001\"}, \"opt_out\": true}, \"/t/late\": {\"pause\": {\"until\": 1799999995, \"session\": \"someone-else\"}, \"opt_out\": true}}}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionEnd",
   "expect": {
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": "{\n  \"projects\": {\n    \"/t/fixed\": {\n      \"opt_out\": true,\n      \"pause\": {\n        \"session\": \"5e55-0001\",\n        \"until\": 1800000500,\n        \"until_session_end\": false\n      }\n    },\n    \"/t/late\": {\n      \"opt_out\": true\n    },\n    \"/t/other\": {\n      \"pause\": {\n        \"session\": \"someone-else\",\n        \"until\": 1800000500,\n        \"until_session_end\": true\n      }\n    }\n  },\n  \"settings\": {\n    \"max_files\": 7\n  }\n}\n",
     "/t/project/.janitor/logs/auto-commit.log": "[<NOW>] [s:5e55-000] pause cleared: its session ended\n",
     "/t/project/.janitor/state/session-clean-exit.ts": "1800000000"
    }
   },
   "name": "session end clears the pause of this session",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionEnd",
    "reason": "clear",
    "session_id": "5e55-0001",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/base/.claude",
     "/t/base/.claude/plugins",
     "/t/base/.claude/plugins/data",
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins",
     "/t/project"
    ],
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": "{\"settings\": {}, \"projects\": {\"/t/other\": {\"pause\": {\"until\": 1800000500, \"until_session_end\": true, \"session\": \"someone-else\"}}}}"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "SessionEnd",
   "expect": {
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": "{\n  \"projects\": {\n    \"/t/other\": {\n      \"pause\": {\n        \"session\": \"someone-else\",\n        \"until\": 1800000500,\n        \"until_session_end\": true\n      }\n    }\n  },\n  \"settings\": {}\n}\n",
     "/t/project/.janitor/state/session-clean-exit.ts": "1800000000"
    }
   },
   "name": "session end leaves the pause of another session",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionEnd",
    "reason": "resume",
    "session_id": "5e55-0001",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {
    "AIMAESTRO_AGENT": "1"
   },
   "event": "SessionEnd",
   "expect": {
    "files": {
     "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": "{\n  \"projects\": {},\n  \"settings\": {}\n}\n",
     "/t/project/.janitor/state/session-clean-exit.ts": "1800000000"
    }
   },
   "name": "session end inside an ai-maestro agent",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "SessionEnd",
    "reason": "other",
    "session_id": "5e55-0001",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/last-run-mcp-config-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-project-memory-tracked.ts": "1700000000",
     "/t/project/.janitor/state/last-run-settings-scope-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-tracked-ignored.ts": "1700000000"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "ConfigChange",
   "expect": {
    "files": {
     "/t/project/.janitor/state/last-run-mcp-config-drift.ts": null,
     "/t/project/.janitor/state/last-run-settings-scope-drift.ts": null
    }
   },
   "name": "config change, user_settings",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "ConfigChange",
    "session_id": "5e55-0001",
    "source": "user_settings",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/last-run-mcp-config-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-project-memory-tracked.ts": "1700000000",
     "/t/project/.janitor/state/last-run-settings-scope-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-tracked-ignored.ts": "1700000000"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "ConfigChange",
   "expect": {
    "files": {
     "/t/project/.janitor/state/last-run-mcp-config-drift.ts": null,
     "/t/project/.janitor/state/last-run-settings-scope-drift.ts": null
    }
   },
   "name": "config change, project_settings",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "ConfigChange",
    "session_id": "5e55-0001",
    "source": "project_settings",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/last-run-mcp-config-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-project-memory-tracked.ts": "1700000000",
     "/t/project/.janitor/state/last-run-settings-scope-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-tracked-ignored.ts": "1700000000"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "ConfigChange",
   "expect": {
    "files": {
     "/t/project/.janitor/state/last-run-mcp-config-drift.ts": null,
     "/t/project/.janitor/state/last-run-settings-scope-drift.ts": null
    }
   },
   "name": "config change, skills",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "ConfigChange",
    "session_id": "5e55-0001",
    "source": "skills",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "ConfigChange",
   "expect": {
    "files": {}
   },
   "name": "config change, nothing to mark",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "hook_event_name": "ConfigChange",
    "session_id": "5e55-0001",
    "source": "local_settings",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/last-run-mcp-config-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-project-memory-tracked.ts": "1700000000",
     "/t/project/.janitor/state/last-run-settings-scope-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-tracked-ignored.ts": "1700000000"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "FileChanged",
   "expect": {
    "files": {
     "/t/project/.janitor/state/last-run-project-memory-tracked.ts": null,
     "/t/project/.janitor/state/last-run-tracked-ignored.ts": null,
     "/t/project/.janitor/state/watch-paths-observed.ts": "1800000000"
    }
   },
   "name": "file changed, .gitignore",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "event": "change",
    "file_path": "/t/project/.gitignore",
    "hook_event_name": "FileChanged",
    "session_id": "5e55-0001",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/last-run-mcp-config-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-project-memory-tracked.ts": "1700000000",
     "/t/project/.janitor/state/last-run-settings-scope-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-tracked-ignored.ts": "1700000000"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "FileChanged",
   "expect": {
    "files": {
     "/t/project/.janitor/state/last-run-mcp-config-drift.ts": null,
     "/t/project/.janitor/state/watch-paths-observed.ts": "1800000000"
    }
   },
   "name": "file changed, .mcp.json",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "event": "change",
    "file_path": "/t/project/.mcp.json",
    "hook_event_name": "FileChanged",
    "session_id": "5e55-0001",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project",
     "/t/project/.janitor",
     "/t/project/.janitor/state"
    ],
    "files": {
     "/t/project/.janitor/state/last-run-mcp-config-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-project-memory-tracked.ts": "1700000000",
     "/t/project/.janitor/state/last-run-settings-scope-drift.ts": "1700000000",
     "/t/project/.janitor/state/last-run-tracked-ignored.ts": "1700000000"
    },
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "FileChanged",
   "expect": {
    "files": {
     "/t/project/.janitor/state/watch-paths-observed.ts": "1800000000"
    }
   },
   "name": "file changed, README.md",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "event": "change",
    "file_path": "/t/project/README.md",
    "hook_event_name": "FileChanged",
    "session_id": "5e55-0001",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  },
  {
   "before": {
    "dirs": [
     "/t/base",
     "/t/project"
    ],
    "files": {},
    "links": {}
   },
   "claudeArgs": "python3 <ARGS>",
   "enabledPlugins": {},
   "env": {},
   "event": "FileChanged",
   "expect": {
    "files": {
     "/t/project/.janitor/state/watch-paths-observed.ts": "1800000000"
    }
   },
   "name": "file removed, .mcp.json",
   "options": {},
   "outside": [],
   "payload": {
    "cwd": "/t/project",
    "event": "unlink",
    "file_path": "/t/project/.mcp.json",
    "hook_event_name": "FileChanged",
    "session_id": "5e55-0001",
    "transcript_path": "/t/none.jsonl"
   },
   "vcs": {
    "/t/project": null
   }
  }
 ],
 "now": 1800000000,
 "sessionId": "5e55-0001"
}
