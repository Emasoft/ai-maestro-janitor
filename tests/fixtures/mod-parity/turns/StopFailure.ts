// Recorded by scripts_dev/record-turns.py from the Python hooks (TRDD-HYHUEHDK). Never edited by hand.
export default [
 {
  "event": "StopFailure",
  "name": "a rate limit",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "rate_limit",
     "last_assistant_message": "You've hit your limit \u00b7 resets 3pm"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:06+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "a rate limit with a token log, twice",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "rate_limit",
     "last_assistant_message": "You've hit your limit \u00b7 resets 3pm"
    },
    "change": {
     "/private/tmp/turns-rec/p/.janitor": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"ts\": 1789999990, \"input\": 1, \"output\": 2, \"cache_read\": 109, \"cache_creation\": 4}\n{\"ts\": 1789978400, \"output\": 1000}\n{\"ts\": 1789308800, \"output\": 5}\n{\"ts\": \"x\", \"output\": 7}\n{\"ts\": 1790000005, \"output\": 9}\nbroken\n[2]\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:06+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":17,\"roll_7d\":1017,\"n\":5}\n"
    },
    "started": []
   },
   {
    "now": 1790000060,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "rate_limit",
     "last_assistant_message": "You've hit your limit \u00b7 resets 3pm"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:06+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n[2026-12-23T16:30:07+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000060",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n{\"ts\":1790000060,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":17,\"roll_7d\":1017,\"n\":5}\n{\"ts\":1790000060,\"roll_5h\":26,\"roll_7d\":1026,\"n\":5}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "a rate limit with the rotator on",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "rate_limit",
     "last_assistant_message": "You've hit your limit \u00b7 resets 3pm"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/oauth-rotator": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/oauth-rotator/opt-in.flag": {
      "mtimeMs": 1789995000000.0,
      "text": ""
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/oauth-rotator/recovery-requested.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:07+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n[2026-12-23T16:30:07+0000] [s:5e551011] rate limit: fired detached rotator auto (rotate away only; cap learning is off, TRDD-AWIWXJIG)\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/oauth_rotator/rotator.py",
      "auto"
     ]
    ]
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "a rate limit with another state folder",
  "env": {
   "JANITOR_GLOBAL_STATE_DIR": "/private/tmp/turns-rec/x/global",
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "rate_limit",
     "last_assistant_message": "You've hit your limit \u00b7 resets 3pm"
    },
    "change": {
     "/private/tmp/turns-rec/x/oauth-rotator": {
      "dir": true
     },
     "/private/tmp/turns-rec/x/oauth-rotator/opt-in.flag": {
      "mtimeMs": 1789995000000.0,
      "text": ""
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:07+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n[2026-12-23T16:30:07+0000] [s:5e551011] rate limit: fired detached rotator auto (rotate away only; cap learning is off, TRDD-AWIWXJIG)\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n",
     "/private/tmp/turns-rec/x/oauth-rotator/recovery-requested.ts": "1790000000"
    },
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/oauth_rotator/rotator.py",
      "auto"
     ]
    ]
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "an old flag is stamped anew",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "rate_limit",
     "last_assistant_message": "You've hit your limit \u00b7 resets 3pm"
    },
    "change": {
     "/private/tmp/turns-rec/p/.janitor": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": {
      "mtimeMs": 1789995000000.0,
      "text": ""
     },
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": {
      "mtimeMs": 1789995000000.0,
      "text": "5"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:07+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "a dead login",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "authentication_failed",
     "last_assistant_message": "401"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/oauth-rotator": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/oauth-rotator/state.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"live_email\": \"account-one\", \"slots\": {\"account-one\": {\"expires_at\": 1800000000000}}}"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/oauth-rotator/auth-failed.json": "{\"ts\": 1790000000, \"kind\": \"authentication_failed\", \"live_email\": \"account-one\", \"live_exp\": 1800000000.0}",
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:08+0000] [s:5e551011] turn-ending API error captured (type=authentication_failed); dispatch will emit resume cue on next heartbeat fire\n[2026-12-23T16:30:08+0000] [s:5e551011] authentication_failed: credential rejected \u2014 rotation (daemon's next tick) is the fix, not a window reset\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"authentication_failed\",\"msg\":\"401\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "a dead login without rotator state",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "authentication_failed"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/oauth-rotator/auth-failed.json": "{\"ts\": 1790000000, \"kind\": \"authentication_failed\", \"live_email\": null, \"live_exp\": null}",
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:08+0000] [s:5e551011] turn-ending API error captured (type=authentication_failed); dispatch will emit resume cue on next heartbeat fire\n[2026-12-23T16:30:08+0000] [s:5e551011] authentication_failed: credential rejected \u2014 rotation (daemon's next tick) is the fix, not a window reset\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"authentication_failed\",\"msg\":\"\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "a dead login, state in the older folder",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "oauth_org_not_allowed"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/account-rotator": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/account-rotator/state.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"live_email\": \"account-one\", \"slots\": {\"account-one\": {\"expires_at\": 1800000000}}}"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/h/.claude/account-rotator/auth-failed.json": "{\"ts\": 1790000000, \"kind\": \"oauth_org_not_allowed\", \"live_email\": \"account-one\", \"live_exp\": 1800000000.0}",
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:09+0000] [s:5e551011] turn-ending API error captured (type=oauth_org_not_allowed); dispatch will emit resume cue on next heartbeat fire\n[2026-12-23T16:30:09+0000] [s:5e551011] oauth_org_not_allowed: credential rejected \u2014 rotation (daemon's next tick) is the fix, not a window reset\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"oauth_org_not_allowed\",\"msg\":\"\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "a billing error",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "billing_error",
     "last_assistant_message": "credit"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:09+0000] [s:5e551011] turn-ending API error captured (type=billing_error); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/findings-ledger.ndjsonl": "{\"ts\":1790000000,\"sev\":\"HIGH\",\"code\":\"STOP-FAILURE-BILLING\",\"src\":\"stop-failure\",\"ref\":\"-\",\"msg\":\"turn ended with billing_error \\u2014 no window reset or rotation can clear this; human action needed\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"billing_error\",\"msg\":\"credit\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "a billing error with the ledger off",
  "env": {
   "CLAUDE_PLUGIN_OPTION_FINDINGS_LEDGER_ENABLED": "false",
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "billing_error"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:10+0000] [s:5e551011] turn-ending API error captured (type=billing_error); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"billing_error\",\"msg\":\"\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "the documented field names",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error_type": "overloaded",
     "error_message": "busy"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:10+0000] [s:5e551011] turn-ending API error captured (type=overloaded); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"overloaded\",\"msg\":\"busy\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "no fields at all",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:10+0000] [s:5e551011] turn-ending API error captured (type=unknown); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"unknown\",\"msg\":\"\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "long texts are cut",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
     "last_assistant_message": "\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00\ud83d\ude00"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:11+0000] [s:5e551011] turn-ending API error captured (type=eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee\",\"msg\":\"\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\\ud83d\\ude00\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "the event log keeps its last 500",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "rate_limit",
     "last_assistant_message": "You've hit your limit \u00b7 resets 3pm"
    },
    "change": {
     "/private/tmp/turns-rec/p/.janitor": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"ts\":0}\n{\"ts\":1}\n{\"ts\":2}\n{\"ts\":3}\n{\"ts\":4}\n{\"ts\":5}\n{\"ts\":6}\n{\"ts\":7}\n{\"ts\":8}\n{\"ts\":9}\n{\"ts\":10}\n{\"ts\":11}\n{\"ts\":12}\n{\"ts\":13}\n{\"ts\":14}\n{\"ts\":15}\n{\"ts\":16}\n{\"ts\":17}\n{\"ts\":18}\n{\"ts\":19}\n{\"ts\":20}\n{\"ts\":21}\n{\"ts\":22}\n{\"ts\":23}\n{\"ts\":24}\n{\"ts\":25}\n{\"ts\":26}\n{\"ts\":27}\n{\"ts\":28}\n{\"ts\":29}\n{\"ts\":30}\n{\"ts\":31}\n{\"ts\":32}\n{\"ts\":33}\n{\"ts\":34}\n{\"ts\":35}\n{\"ts\":36}\n{\"ts\":37}\n{\"ts\":38}\n{\"ts\":39}\n{\"ts\":40}\n{\"ts\":41}\n{\"ts\":42}\n{\"ts\":43}\n{\"ts\":44}\n{\"ts\":45}\n{\"ts\":46}\n{\"ts\":47}\n{\"ts\":48}\n{\"ts\":49}\n{\"ts\":50}\n{\"ts\":51}\n{\"ts\":52}\n{\"ts\":53}\n{\"ts\":54}\n{\"ts\":55}\n{\"ts\":56}\n{\"ts\":57}\n{\"ts\":58}\n{\"ts\":59}\n{\"ts\":60}\n{\"ts\":61}\n{\"ts\":62}\n{\"ts\":63}\n{\"ts\":64}\n{\"ts\":65}\n{\"ts\":66}\n{\"ts\":67}\n{\"ts\":68}\n{\"ts\":69}\n{\"ts\":70}\n{\"ts\":71}\n{\"ts\":72}\n{\"ts\":73}\n{\"ts\":74}\n{\"ts\":75}\n{\"ts\":76}\n{\"ts\":77}\n{\"ts\":78}\n{\"ts\":79}\n{\"ts\":80}\n{\"ts\":81}\n{\"ts\":82}\n{\"ts\":83}\n{\"ts\":84}\n{\"ts\":85}\n{\"ts\":86}\n{\"ts\":87}\n{\"ts\":88}\n{\"ts\":89}\n{\"ts\":90}\n{\"ts\":91}\n{\"ts\":92}\n{\"ts\":93}\n{\"ts\":94}\n{\"ts\":95}\n{\"ts\":96}\n{\"ts\":97}\n{\"ts\":98}\n{\"ts\":99}\n{\"ts\":100}\n{\"ts\":101}\n{\"ts\":102}\n{\"ts\":103}\n{\"ts\":104}\n{\"ts\":105}\n{\"ts\":106}\n{\"ts\":107}\n{\"ts\":108}\n{\"ts\":109}\n{\"ts\":110}\n{\"ts\":111}\n{\"ts\":112}\n{\"ts\":113}\n{\"ts\":114}\n{\"ts\":115}\n{\"ts\":116}\n{\"ts\":117}\n{\"ts\":118}\n{\"ts\":119}\n{\"ts\":120}\n{\"ts\":121}\n{\"ts\":122}\n{\"ts\":123}\n{\"ts\":124}\n{\"ts\":125}\n{\"ts\":126}\n{\"ts\":127}\n{\"ts\":128}\n{\"ts\":129}\n{\"ts\":130}\n{\"ts\":131}\n{\"ts\":132}\n{\"ts\":133}\n{\"ts\":134}\n{\"ts\":135}\n{\"ts\":136}\n{\"ts\":137}\n{\"ts\":138}\n{\"ts\":139}\n{\"ts\":140}\n{\"ts\":141}\n{\"ts\":142}\n{\"ts\":143}\n{\"ts\":144}\n{\"ts\":145}\n{\"ts\":146}\n{\"ts\":147}\n{\"ts\":148}\n{\"ts\":149}\n{\"ts\":150}\n{\"ts\":151}\n{\"ts\":152}\n{\"ts\":153}\n{\"ts\":154}\n{\"ts\":155}\n{\"ts\":156}\n{\"ts\":157}\n{\"ts\":158}\n{\"ts\":159}\n{\"ts\":160}\n{\"ts\":161}\n{\"ts\":162}\n{\"ts\":163}\n{\"ts\":164}\n{\"ts\":165}\n{\"ts\":166}\n{\"ts\":167}\n{\"ts\":168}\n{\"ts\":169}\n{\"ts\":170}\n{\"ts\":171}\n{\"ts\":172}\n{\"ts\":173}\n{\"ts\":174}\n{\"ts\":175}\n{\"ts\":176}\n{\"ts\":177}\n{\"ts\":178}\n{\"ts\":179}\n{\"ts\":180}\n{\"ts\":181}\n{\"ts\":182}\n{\"ts\":183}\n{\"ts\":184}\n{\"ts\":185}\n{\"ts\":186}\n{\"ts\":187}\n{\"ts\":188}\n{\"ts\":189}\n{\"ts\":190}\n{\"ts\":191}\n{\"ts\":192}\n{\"ts\":193}\n{\"ts\":194}\n{\"ts\":195}\n{\"ts\":196}\n{\"ts\":197}\n{\"ts\":198}\n{\"ts\":199}\n{\"ts\":200}\n{\"ts\":201}\n{\"ts\":202}\n{\"ts\":203}\n{\"ts\":204}\n{\"ts\":205}\n{\"ts\":206}\n{\"ts\":207}\n{\"ts\":208}\n{\"ts\":209}\n{\"ts\":210}\n{\"ts\":211}\n{\"ts\":212}\n{\"ts\":213}\n{\"ts\":214}\n{\"ts\":215}\n{\"ts\":216}\n{\"ts\":217}\n{\"ts\":218}\n{\"ts\":219}\n{\"ts\":220}\n{\"ts\":221}\n{\"ts\":222}\n{\"ts\":223}\n{\"ts\":224}\n{\"ts\":225}\n{\"ts\":226}\n{\"ts\":227}\n{\"ts\":228}\n{\"ts\":229}\n{\"ts\":230}\n{\"ts\":231}\n{\"ts\":232}\n{\"ts\":233}\n{\"ts\":234}\n{\"ts\":235}\n{\"ts\":236}\n{\"ts\":237}\n{\"ts\":238}\n{\"ts\":239}\n{\"ts\":240}\n{\"ts\":241}\n{\"ts\":242}\n{\"ts\":243}\n{\"ts\":244}\n{\"ts\":245}\n{\"ts\":246}\n{\"ts\":247}\n{\"ts\":248}\n{\"ts\":249}\n{\"ts\":250}\n{\"ts\":251}\n{\"ts\":252}\n{\"ts\":253}\n{\"ts\":254}\n{\"ts\":255}\n{\"ts\":256}\n{\"ts\":257}\n{\"ts\":258}\n{\"ts\":259}\n{\"ts\":260}\n{\"ts\":261}\n{\"ts\":262}\n{\"ts\":263}\n{\"ts\":264}\n{\"ts\":265}\n{\"ts\":266}\n{\"ts\":267}\n{\"ts\":268}\n{\"ts\":269}\n{\"ts\":270}\n{\"ts\":271}\n{\"ts\":272}\n{\"ts\":273}\n{\"ts\":274}\n{\"ts\":275}\n{\"ts\":276}\n{\"ts\":277}\n{\"ts\":278}\n{\"ts\":279}\n{\"ts\":280}\n{\"ts\":281}\n{\"ts\":282}\n{\"ts\":283}\n{\"ts\":284}\n{\"ts\":285}\n{\"ts\":286}\n{\"ts\":287}\n{\"ts\":288}\n{\"ts\":289}\n{\"ts\":290}\n{\"ts\":291}\n{\"ts\":292}\n{\"ts\":293}\n{\"ts\":294}\n{\"ts\":295}\n{\"ts\":296}\n{\"ts\":297}\n{\"ts\":298}\n{\"ts\":299}\n{\"ts\":300}\n{\"ts\":301}\n{\"ts\":302}\n{\"ts\":303}\n{\"ts\":304}\n{\"ts\":305}\n{\"ts\":306}\n{\"ts\":307}\n{\"ts\":308}\n{\"ts\":309}\n{\"ts\":310}\n{\"ts\":311}\n{\"ts\":312}\n{\"ts\":313}\n{\"ts\":314}\n{\"ts\":315}\n{\"ts\":316}\n{\"ts\":317}\n{\"ts\":318}\n{\"ts\":319}\n{\"ts\":320}\n{\"ts\":321}\n{\"ts\":322}\n{\"ts\":323}\n{\"ts\":324}\n{\"ts\":325}\n{\"ts\":326}\n{\"ts\":327}\n{\"ts\":328}\n{\"ts\":329}\n{\"ts\":330}\n{\"ts\":331}\n{\"ts\":332}\n{\"ts\":333}\n{\"ts\":334}\n{\"ts\":335}\n{\"ts\":336}\n{\"ts\":337}\n{\"ts\":338}\n{\"ts\":339}\n{\"ts\":340}\n{\"ts\":341}\n{\"ts\":342}\n{\"ts\":343}\n{\"ts\":344}\n{\"ts\":345}\n{\"ts\":346}\n{\"ts\":347}\n{\"ts\":348}\n{\"ts\":349}\n{\"ts\":350}\n{\"ts\":351}\n{\"ts\":352}\n{\"ts\":353}\n{\"ts\":354}\n{\"ts\":355}\n{\"ts\":356}\n{\"ts\":357}\n{\"ts\":358}\n{\"ts\":359}\n{\"ts\":360}\n{\"ts\":361}\n{\"ts\":362}\n{\"ts\":363}\n{\"ts\":364}\n{\"ts\":365}\n{\"ts\":366}\n{\"ts\":367}\n{\"ts\":368}\n{\"ts\":369}\n{\"ts\":370}\n{\"ts\":371}\n{\"ts\":372}\n{\"ts\":373}\n{\"ts\":374}\n{\"ts\":375}\n{\"ts\":376}\n{\"ts\":377}\n{\"ts\":378}\n{\"ts\":379}\n{\"ts\":380}\n{\"ts\":381}\n{\"ts\":382}\n{\"ts\":383}\n{\"ts\":384}\n{\"ts\":385}\n{\"ts\":386}\n{\"ts\":387}\n{\"ts\":388}\n{\"ts\":389}\n{\"ts\":390}\n{\"ts\":391}\n{\"ts\":392}\n{\"ts\":393}\n{\"ts\":394}\n{\"ts\":395}\n{\"ts\":396}\n{\"ts\":397}\n{\"ts\":398}\n{\"ts\":399}\n{\"ts\":400}\n{\"ts\":401}\n{\"ts\":402}\n{\"ts\":403}\n{\"ts\":404}\n{\"ts\":405}\n{\"ts\":406}\n{\"ts\":407}\n{\"ts\":408}\n{\"ts\":409}\n{\"ts\":410}\n{\"ts\":411}\n{\"ts\":412}\n{\"ts\":413}\n{\"ts\":414}\n{\"ts\":415}\n{\"ts\":416}\n{\"ts\":417}\n{\"ts\":418}\n{\"ts\":419}\n{\"ts\":420}\n{\"ts\":421}\n{\"ts\":422}\n{\"ts\":423}\n{\"ts\":424}\n{\"ts\":425}\n{\"ts\":426}\n{\"ts\":427}\n{\"ts\":428}\n{\"ts\":429}\n{\"ts\":430}\n{\"ts\":431}\n{\"ts\":432}\n{\"ts\":433}\n{\"ts\":434}\n{\"ts\":435}\n{\"ts\":436}\n{\"ts\":437}\n{\"ts\":438}\n{\"ts\":439}\n{\"ts\":440}\n{\"ts\":441}\n{\"ts\":442}\n{\"ts\":443}\n{\"ts\":444}\n{\"ts\":445}\n{\"ts\":446}\n{\"ts\":447}\n{\"ts\":448}\n{\"ts\":449}\n{\"ts\":450}\n{\"ts\":451}\n{\"ts\":452}\n{\"ts\":453}\n{\"ts\":454}\n{\"ts\":455}\n{\"ts\":456}\n{\"ts\":457}\n{\"ts\":458}\n{\"ts\":459}\n{\"ts\":460}\n{\"ts\":461}\n{\"ts\":462}\n{\"ts\":463}\n{\"ts\":464}\n{\"ts\":465}\n{\"ts\":466}\n{\"ts\":467}\n{\"ts\":468}\n{\"ts\":469}\n{\"ts\":470}\n{\"ts\":471}\n{\"ts\":472}\n{\"ts\":473}\n{\"ts\":474}\n{\"ts\":475}\n{\"ts\":476}\n{\"ts\":477}\n{\"ts\":478}\n{\"ts\":479}\n{\"ts\":480}\n{\"ts\":481}\n{\"ts\":482}\n{\"ts\":483}\n{\"ts\":484}\n{\"ts\":485}\n{\"ts\":486}\n{\"ts\":487}\n{\"ts\":488}\n{\"ts\":489}\n{\"ts\":490}\n{\"ts\":491}\n{\"ts\":492}\n{\"ts\":493}\n{\"ts\":494}\n{\"ts\":495}\n{\"ts\":496}\n{\"ts\":497}\n{\"ts\":498}\n{\"ts\":499}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:11+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1}\n{\"ts\":2}\n{\"ts\":3}\n{\"ts\":4}\n{\"ts\":5}\n{\"ts\":6}\n{\"ts\":7}\n{\"ts\":8}\n{\"ts\":9}\n{\"ts\":10}\n{\"ts\":11}\n{\"ts\":12}\n{\"ts\":13}\n{\"ts\":14}\n{\"ts\":15}\n{\"ts\":16}\n{\"ts\":17}\n{\"ts\":18}\n{\"ts\":19}\n{\"ts\":20}\n{\"ts\":21}\n{\"ts\":22}\n{\"ts\":23}\n{\"ts\":24}\n{\"ts\":25}\n{\"ts\":26}\n{\"ts\":27}\n{\"ts\":28}\n{\"ts\":29}\n{\"ts\":30}\n{\"ts\":31}\n{\"ts\":32}\n{\"ts\":33}\n{\"ts\":34}\n{\"ts\":35}\n{\"ts\":36}\n{\"ts\":37}\n{\"ts\":38}\n{\"ts\":39}\n{\"ts\":40}\n{\"ts\":41}\n{\"ts\":42}\n{\"ts\":43}\n{\"ts\":44}\n{\"ts\":45}\n{\"ts\":46}\n{\"ts\":47}\n{\"ts\":48}\n{\"ts\":49}\n{\"ts\":50}\n{\"ts\":51}\n{\"ts\":52}\n{\"ts\":53}\n{\"ts\":54}\n{\"ts\":55}\n{\"ts\":56}\n{\"ts\":57}\n{\"ts\":58}\n{\"ts\":59}\n{\"ts\":60}\n{\"ts\":61}\n{\"ts\":62}\n{\"ts\":63}\n{\"ts\":64}\n{\"ts\":65}\n{\"ts\":66}\n{\"ts\":67}\n{\"ts\":68}\n{\"ts\":69}\n{\"ts\":70}\n{\"ts\":71}\n{\"ts\":72}\n{\"ts\":73}\n{\"ts\":74}\n{\"ts\":75}\n{\"ts\":76}\n{\"ts\":77}\n{\"ts\":78}\n{\"ts\":79}\n{\"ts\":80}\n{\"ts\":81}\n{\"ts\":82}\n{\"ts\":83}\n{\"ts\":84}\n{\"ts\":85}\n{\"ts\":86}\n{\"ts\":87}\n{\"ts\":88}\n{\"ts\":89}\n{\"ts\":90}\n{\"ts\":91}\n{\"ts\":92}\n{\"ts\":93}\n{\"ts\":94}\n{\"ts\":95}\n{\"ts\":96}\n{\"ts\":97}\n{\"ts\":98}\n{\"ts\":99}\n{\"ts\":100}\n{\"ts\":101}\n{\"ts\":102}\n{\"ts\":103}\n{\"ts\":104}\n{\"ts\":105}\n{\"ts\":106}\n{\"ts\":107}\n{\"ts\":108}\n{\"ts\":109}\n{\"ts\":110}\n{\"ts\":111}\n{\"ts\":112}\n{\"ts\":113}\n{\"ts\":114}\n{\"ts\":115}\n{\"ts\":116}\n{\"ts\":117}\n{\"ts\":118}\n{\"ts\":119}\n{\"ts\":120}\n{\"ts\":121}\n{\"ts\":122}\n{\"ts\":123}\n{\"ts\":124}\n{\"ts\":125}\n{\"ts\":126}\n{\"ts\":127}\n{\"ts\":128}\n{\"ts\":129}\n{\"ts\":130}\n{\"ts\":131}\n{\"ts\":132}\n{\"ts\":133}\n{\"ts\":134}\n{\"ts\":135}\n{\"ts\":136}\n{\"ts\":137}\n{\"ts\":138}\n{\"ts\":139}\n{\"ts\":140}\n{\"ts\":141}\n{\"ts\":142}\n{\"ts\":143}\n{\"ts\":144}\n{\"ts\":145}\n{\"ts\":146}\n{\"ts\":147}\n{\"ts\":148}\n{\"ts\":149}\n{\"ts\":150}\n{\"ts\":151}\n{\"ts\":152}\n{\"ts\":153}\n{\"ts\":154}\n{\"ts\":155}\n{\"ts\":156}\n{\"ts\":157}\n{\"ts\":158}\n{\"ts\":159}\n{\"ts\":160}\n{\"ts\":161}\n{\"ts\":162}\n{\"ts\":163}\n{\"ts\":164}\n{\"ts\":165}\n{\"ts\":166}\n{\"ts\":167}\n{\"ts\":168}\n{\"ts\":169}\n{\"ts\":170}\n{\"ts\":171}\n{\"ts\":172}\n{\"ts\":173}\n{\"ts\":174}\n{\"ts\":175}\n{\"ts\":176}\n{\"ts\":177}\n{\"ts\":178}\n{\"ts\":179}\n{\"ts\":180}\n{\"ts\":181}\n{\"ts\":182}\n{\"ts\":183}\n{\"ts\":184}\n{\"ts\":185}\n{\"ts\":186}\n{\"ts\":187}\n{\"ts\":188}\n{\"ts\":189}\n{\"ts\":190}\n{\"ts\":191}\n{\"ts\":192}\n{\"ts\":193}\n{\"ts\":194}\n{\"ts\":195}\n{\"ts\":196}\n{\"ts\":197}\n{\"ts\":198}\n{\"ts\":199}\n{\"ts\":200}\n{\"ts\":201}\n{\"ts\":202}\n{\"ts\":203}\n{\"ts\":204}\n{\"ts\":205}\n{\"ts\":206}\n{\"ts\":207}\n{\"ts\":208}\n{\"ts\":209}\n{\"ts\":210}\n{\"ts\":211}\n{\"ts\":212}\n{\"ts\":213}\n{\"ts\":214}\n{\"ts\":215}\n{\"ts\":216}\n{\"ts\":217}\n{\"ts\":218}\n{\"ts\":219}\n{\"ts\":220}\n{\"ts\":221}\n{\"ts\":222}\n{\"ts\":223}\n{\"ts\":224}\n{\"ts\":225}\n{\"ts\":226}\n{\"ts\":227}\n{\"ts\":228}\n{\"ts\":229}\n{\"ts\":230}\n{\"ts\":231}\n{\"ts\":232}\n{\"ts\":233}\n{\"ts\":234}\n{\"ts\":235}\n{\"ts\":236}\n{\"ts\":237}\n{\"ts\":238}\n{\"ts\":239}\n{\"ts\":240}\n{\"ts\":241}\n{\"ts\":242}\n{\"ts\":243}\n{\"ts\":244}\n{\"ts\":245}\n{\"ts\":246}\n{\"ts\":247}\n{\"ts\":248}\n{\"ts\":249}\n{\"ts\":250}\n{\"ts\":251}\n{\"ts\":252}\n{\"ts\":253}\n{\"ts\":254}\n{\"ts\":255}\n{\"ts\":256}\n{\"ts\":257}\n{\"ts\":258}\n{\"ts\":259}\n{\"ts\":260}\n{\"ts\":261}\n{\"ts\":262}\n{\"ts\":263}\n{\"ts\":264}\n{\"ts\":265}\n{\"ts\":266}\n{\"ts\":267}\n{\"ts\":268}\n{\"ts\":269}\n{\"ts\":270}\n{\"ts\":271}\n{\"ts\":272}\n{\"ts\":273}\n{\"ts\":274}\n{\"ts\":275}\n{\"ts\":276}\n{\"ts\":277}\n{\"ts\":278}\n{\"ts\":279}\n{\"ts\":280}\n{\"ts\":281}\n{\"ts\":282}\n{\"ts\":283}\n{\"ts\":284}\n{\"ts\":285}\n{\"ts\":286}\n{\"ts\":287}\n{\"ts\":288}\n{\"ts\":289}\n{\"ts\":290}\n{\"ts\":291}\n{\"ts\":292}\n{\"ts\":293}\n{\"ts\":294}\n{\"ts\":295}\n{\"ts\":296}\n{\"ts\":297}\n{\"ts\":298}\n{\"ts\":299}\n{\"ts\":300}\n{\"ts\":301}\n{\"ts\":302}\n{\"ts\":303}\n{\"ts\":304}\n{\"ts\":305}\n{\"ts\":306}\n{\"ts\":307}\n{\"ts\":308}\n{\"ts\":309}\n{\"ts\":310}\n{\"ts\":311}\n{\"ts\":312}\n{\"ts\":313}\n{\"ts\":314}\n{\"ts\":315}\n{\"ts\":316}\n{\"ts\":317}\n{\"ts\":318}\n{\"ts\":319}\n{\"ts\":320}\n{\"ts\":321}\n{\"ts\":322}\n{\"ts\":323}\n{\"ts\":324}\n{\"ts\":325}\n{\"ts\":326}\n{\"ts\":327}\n{\"ts\":328}\n{\"ts\":329}\n{\"ts\":330}\n{\"ts\":331}\n{\"ts\":332}\n{\"ts\":333}\n{\"ts\":334}\n{\"ts\":335}\n{\"ts\":336}\n{\"ts\":337}\n{\"ts\":338}\n{\"ts\":339}\n{\"ts\":340}\n{\"ts\":341}\n{\"ts\":342}\n{\"ts\":343}\n{\"ts\":344}\n{\"ts\":345}\n{\"ts\":346}\n{\"ts\":347}\n{\"ts\":348}\n{\"ts\":349}\n{\"ts\":350}\n{\"ts\":351}\n{\"ts\":352}\n{\"ts\":353}\n{\"ts\":354}\n{\"ts\":355}\n{\"ts\":356}\n{\"ts\":357}\n{\"ts\":358}\n{\"ts\":359}\n{\"ts\":360}\n{\"ts\":361}\n{\"ts\":362}\n{\"ts\":363}\n{\"ts\":364}\n{\"ts\":365}\n{\"ts\":366}\n{\"ts\":367}\n{\"ts\":368}\n{\"ts\":369}\n{\"ts\":370}\n{\"ts\":371}\n{\"ts\":372}\n{\"ts\":373}\n{\"ts\":374}\n{\"ts\":375}\n{\"ts\":376}\n{\"ts\":377}\n{\"ts\":378}\n{\"ts\":379}\n{\"ts\":380}\n{\"ts\":381}\n{\"ts\":382}\n{\"ts\":383}\n{\"ts\":384}\n{\"ts\":385}\n{\"ts\":386}\n{\"ts\":387}\n{\"ts\":388}\n{\"ts\":389}\n{\"ts\":390}\n{\"ts\":391}\n{\"ts\":392}\n{\"ts\":393}\n{\"ts\":394}\n{\"ts\":395}\n{\"ts\":396}\n{\"ts\":397}\n{\"ts\":398}\n{\"ts\":399}\n{\"ts\":400}\n{\"ts\":401}\n{\"ts\":402}\n{\"ts\":403}\n{\"ts\":404}\n{\"ts\":405}\n{\"ts\":406}\n{\"ts\":407}\n{\"ts\":408}\n{\"ts\":409}\n{\"ts\":410}\n{\"ts\":411}\n{\"ts\":412}\n{\"ts\":413}\n{\"ts\":414}\n{\"ts\":415}\n{\"ts\":416}\n{\"ts\":417}\n{\"ts\":418}\n{\"ts\":419}\n{\"ts\":420}\n{\"ts\":421}\n{\"ts\":422}\n{\"ts\":423}\n{\"ts\":424}\n{\"ts\":425}\n{\"ts\":426}\n{\"ts\":427}\n{\"ts\":428}\n{\"ts\":429}\n{\"ts\":430}\n{\"ts\":431}\n{\"ts\":432}\n{\"ts\":433}\n{\"ts\":434}\n{\"ts\":435}\n{\"ts\":436}\n{\"ts\":437}\n{\"ts\":438}\n{\"ts\":439}\n{\"ts\":440}\n{\"ts\":441}\n{\"ts\":442}\n{\"ts\":443}\n{\"ts\":444}\n{\"ts\":445}\n{\"ts\":446}\n{\"ts\":447}\n{\"ts\":448}\n{\"ts\":449}\n{\"ts\":450}\n{\"ts\":451}\n{\"ts\":452}\n{\"ts\":453}\n{\"ts\":454}\n{\"ts\":455}\n{\"ts\":456}\n{\"ts\":457}\n{\"ts\":458}\n{\"ts\":459}\n{\"ts\":460}\n{\"ts\":461}\n{\"ts\":462}\n{\"ts\":463}\n{\"ts\":464}\n{\"ts\":465}\n{\"ts\":466}\n{\"ts\":467}\n{\"ts\":468}\n{\"ts\":469}\n{\"ts\":470}\n{\"ts\":471}\n{\"ts\":472}\n{\"ts\":473}\n{\"ts\":474}\n{\"ts\":475}\n{\"ts\":476}\n{\"ts\":477}\n{\"ts\":478}\n{\"ts\":479}\n{\"ts\":480}\n{\"ts\":481}\n{\"ts\":482}\n{\"ts\":483}\n{\"ts\":484}\n{\"ts\":485}\n{\"ts\":486}\n{\"ts\":487}\n{\"ts\":488}\n{\"ts\":489}\n{\"ts\":490}\n{\"ts\":491}\n{\"ts\":492}\n{\"ts\":493}\n{\"ts\":494}\n{\"ts\":495}\n{\"ts\":496}\n{\"ts\":497}\n{\"ts\":498}\n{\"ts\":499}\n{\"ts\":1790000000,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "inside a harness agent",
  "env": {
   "AIMAESTRO_AGENT": "1",
   "AMP_AGENT_ID": "agent-7",
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "rate_limit",
     "last_assistant_message": "You've hit your limit \u00b7 resets 3pm"
    },
    "change": {
     "/private/tmp/turns-rec/h/.local": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.local/bin": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.local/bin/aimaestro-continuity.sh": {
      "mtimeMs": 1789995000000.0,
      "x": true,
      "text": "#!/bin/sh\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:11+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n[2026-12-23T16:30:11+0000] [s:5e551011] harness: fired detached ensure-resume for agent agent-7\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": [
     [
      "/private/tmp/turns-rec/h/.local/bin/aimaestro-continuity.sh",
      "ensure-resume",
      "agent-7"
     ]
    ]
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "inside a harness agent without its tool",
  "env": {
   "AMP_AGENT_ID": "agent-7",
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "rate_limit",
     "last_assistant_message": "You've hit your limit \u00b7 resets 3pm"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:11+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "StopFailure",
  "name": "a harness flag without an agent id",
  "env": {
   "THIS_IS_AIMAESTRO": "true",
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "StopFailure",
     "error": "rate_limit",
     "last_assistant_message": "You've hit your limit \u00b7 resets 3pm"
    },
    "change": {
     "/private/tmp/turns-rec/h/.local": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.local/bin": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.local/bin/aimaestro-continuity.sh": {
      "mtimeMs": 1789995000000.0,
      "x": true,
      "text": "#!/bin/sh\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/stop-failure.log": "[2026-12-23T16:30:12+0000] [s:5e551011] turn-ending API error captured (type=rate_limit); dispatch will emit resume cue on next heartbeat fire\n",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited-since.ts": "1790000000",
     "/private/tmp/turns-rec/p/.janitor/state/rate-limited.flag": "",
     "/private/tmp/turns-rec/p/.janitor/state/stop-failure-events.jsonl": "{\"ts\":1790000000,\"error\":\"rate_limit\",\"msg\":\"You've hit your limit \\u00b7 resets 3pm\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/window-exhaustion.jsonl": "{\"ts\":1790000000,\"roll_5h\":0,\"roll_7d\":0,\"n\":0}\n"
    },
    "started": []
   }
  ]
 }
]
