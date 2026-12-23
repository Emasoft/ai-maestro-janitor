// Recorded by scripts_dev/record-turns.py from the Python hooks (TRDD-HYHUEHDK). Never edited by hand.
export default [
 {
  "event": "Stop",
  "name": "meter: a person's turn",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"old question\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m0\", \"message\": {\"id\": \"m0\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 999, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"do it\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"a\"}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"tool_use\", \"id\": \"t1\", \"name\": \"Bash\", \"input\": {}}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": [{\"type\": \"tool_result\", \"tool_use_id\": \"t1\", \"content\": \"ok\"}]}}\n{\"type\": \"assistant\", \"uuid\": \"u-m2\", \"message\": {\"id\": \"m2\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 1, \"output_tokens\": 2, \"cache_read_input_tokens\": 33, \"cache_creation_input_tokens\": 4}}}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1790000000,\"heartbeat\":false,\"input\":11,\"output\":7,\"cache_read\":133,\"cache_creation\":24,\"assistant_msgs\":2,\"tool_calls\":1}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: two turns in a row",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"old question\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m0\", \"message\": {\"id\": \"m0\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 999, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"do it\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"a\"}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"tool_use\", \"id\": \"t1\", \"name\": \"Bash\", \"input\": {}}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": [{\"type\": \"tool_result\", \"tool_use_id\": \"t1\", \"content\": \"ok\"}]}}\n{\"type\": \"assistant\", \"uuid\": \"u-m2\", \"message\": {\"id\": \"m2\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 1, \"output_tokens\": 2, \"cache_read_input_tokens\": 33, \"cache_creation_input_tokens\": 4}}}\n"
     },
     "/private/tmp/turns-rec/p/.janitor": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"ts\":1,\"input\":2}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1,\"input\":2}\n{\"ts\":1790000000,\"heartbeat\":false,\"input\":11,\"output\":7,\"cache_read\":133,\"cache_creation\":24,\"assistant_msgs\":2,\"tool_calls\":1}\n"
    },
    "started": []
   },
   {
    "now": 1790000060,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "Stop",
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl",
     "stop_hook_active": false
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1,\"input\":2}\n{\"ts\":1790000000,\"heartbeat\":false,\"input\":11,\"output\":7,\"cache_read\":133,\"cache_creation\":24,\"assistant_msgs\":2,\"tool_calls\":1}\n{\"ts\":1790000060,\"heartbeat\":false,\"input\":11,\"output\":7,\"cache_read\":133,\"cache_creation\":24,\"assistant_msgs\":2,\"tool_calls\":1}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: a heartbeat, quiet",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"[janitor-heartbeat]\\nuv run stub.py\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"tool_use\", \"id\": \"t1\", \"name\": \"Bash\", \"input\": {}}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": [{\"type\": \"tool_result\", \"tool_use_id\": \"t1\", \"content\": \"[janitor-quiet]\"}]}}\n{\"type\": \"assistant\", \"uuid\": \"u-m2\", \"message\": {\"id\": \"m2\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/token-meter-kind.jsonl": "{\"id\":1790000000,\"kind\":\"quiet\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1790000000,\"heartbeat\":true,\"input\":20,\"output\":10,\"cache_read\":200,\"cache_creation\":40,\"assistant_msgs\":2,\"tool_calls\":1}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: a heartbeat, memory",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"[janitor-heartbeat]\\nuv run stub.py\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"tool_use\", \"id\": \"t1\", \"name\": \"Bash\", \"input\": {}}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": [{\"type\": \"tool_result\", \"tool_use_id\": \"t1\", \"content\": \"drift line\\n[janitor-memory-consolidate]\\n[janitor-renew]\"}]}}\n{\"type\": \"assistant\", \"uuid\": \"u-m2\", \"message\": {\"id\": \"m2\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/token-meter-kind.jsonl": "{\"id\":1790000000,\"kind\":\"memory-consolidate\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1790000000,\"heartbeat\":true,\"input\":20,\"output\":10,\"cache_read\":200,\"cache_creation\":40,\"assistant_msgs\":2,\"tool_calls\":1}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: a heartbeat, drift only",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"[janitor-heartbeat]\\nuv run stub.py\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"tool_use\", \"id\": \"t1\", \"name\": \"Bash\", \"input\": {}}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": [{\"type\": \"tool_result\", \"tool_use_id\": \"t1\", \"content\": \"see [janitor-quiet] here\"}]}}\n{\"type\": \"assistant\", \"uuid\": \"u-m2\", \"message\": {\"id\": \"m2\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/token-meter-kind.jsonl": "{\"id\":1790000000,\"kind\":\"drift-only\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1790000000,\"heartbeat\":true,\"input\":20,\"output\":10,\"cache_read\":200,\"cache_creation\":40,\"assistant_msgs\":2,\"tool_calls\":1}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: a heartbeat, blocks",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"[janitor-heartbeat]\\nuv run stub.py\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"tool_use\", \"id\": \"t1\", \"name\": \"Bash\", \"input\": {}}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": [{\"type\": \"tool_result\", \"tool_use_id\": \"t1\", \"content\": [{\"type\": \"text\", \"text\": \"[janitor-renew]\"}]}]}}\n{\"type\": \"assistant\", \"uuid\": \"u-m2\", \"message\": {\"id\": \"m2\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/token-meter-kind.jsonl": "{\"id\":1790000000,\"kind\":\"renew\"}\n",
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1790000000,\"heartbeat\":true,\"input\":20,\"output\":10,\"cache_read\":200,\"cache_creation\":40,\"assistant_msgs\":2,\"tool_calls\":1}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: a turn without an answer",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"do it\"}}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1790000000,\"heartbeat\":false,\"input\":0,\"output\":0,\"cache_read\":0,\"cache_creation\":0,\"assistant_msgs\":0,\"tool_calls\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: no prompt in reach",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": [{\"type\": \"tool_result\", \"tool_use_id\": \"t1\", \"content\": \"x\"}]}}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: broken lines and a raw separator",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"do \\u2028 it\"}}\n{broken\n[1]\n\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"assistant\", \"mess\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1790000000,\"heartbeat\":false,\"input\":10,\"output\":5,\"cache_read\":100,\"cache_creation\":20,\"assistant_msgs\":1,\"tool_calls\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: messages without an id",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"x\"}}\n{\"type\": \"assistant\", \"uuid\": \"a\", \"message\": {\"usage\": {\"output_tokens\": 3}}}\n{\"type\": \"assistant\", \"uuid\": \"b\", \"message\": {\"usage\": {\"output_tokens\": 4}, \"content\": \"text\"}}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1790000000,\"heartbeat\":false,\"input\":0,\"output\":7,\"cache_read\":0,\"cache_creation\":0,\"assistant_msgs\":2,\"tool_calls\":0}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: a missing transcript",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: no transcript path",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "meter: the pane mapping",
  "env": {
   "TMUX_PANE": "%3",
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl": {
      "mtimeMs": 1789999999000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"old question\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m0\", \"message\": {\"id\": \"m0\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 999, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"do it\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"a\"}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"tool_use\", \"id\": \"t1\", \"name\": \"Bash\", \"input\": {}}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": [{\"type\": \"tool_result\", \"tool_use_id\": \"t1\", \"content\": \"ok\"}]}}\n{\"type\": \"assistant\", \"uuid\": \"u-m2\", \"message\": {\"id\": \"m2\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 1, \"output_tokens\": 2, \"cache_read_input_tokens\": 33, \"cache_creation_input_tokens\": 4}}}\n"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pane-transcript.%3.txt": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl\n",
     "/private/tmp/turns-rec/p/.janitor/state/token-meter.jsonl": "{\"ts\":1790000000,\"heartbeat\":false,\"input\":11,\"output\":7,\"cache_read\":133,\"cache_creation\":24,\"assistant_msgs\":2,\"tool_calls\":1}\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "login marker: cleared by a good turn",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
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
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/oauth-rotator/auth-failed.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"ts\": 1, \"kind\": \"x\", \"live_email\": null, \"live_exp\": null}"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/oauth-rotator/auth-failed.json": null,
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: not inside a git repository\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "login marker: cleared in the older folder",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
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
      "text": "{\"live_email\": \"account-one\", \"slots\": {\"account-one\": {\"expires_at\": 1800000000000}}}"
     },
     "/private/tmp/turns-rec/h/.claude/account-rotator/auth-failed.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"ts\": 1, \"kind\": \"x\", \"live_email\": null, \"live_exp\": null}"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/h/.claude/account-rotator/auth-failed.json": null
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: nothing changed",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "a\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043361836.2573,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] nothing to commit\n"
    },
    "started": [],
    "worker": "nothing"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a changed file",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043363308.6208,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: only an untracked file",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "a\n"
     },
     "/private/tmp/turns-rec/p/new.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043364370.363,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000?? new.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] nothing to commit\n"
    },
    "started": [],
    "worker": "nothing"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: only the design folder",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/design": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "a"
     },
     "/private/tmp/turns-rec/p/design/tasks": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/design/y.md": {
      "mtimeMs": 1789995000000.0,
      "text": "longer"
     },
     "/private/tmp/turns-rec/p/design/tasks/x.md": {
      "mtimeMs": 1789995000000.0,
      "text": "longer"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043365725.9175,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M design/tasks/x.md\u0000 M design/y.md\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] nothing to commit: 2 path(s) excluded by exclude_globs\n"
    },
    "started": [],
    "worker": "nothing"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: the design folder and another file",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/design": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/design/x.md": {
      "mtimeMs": 1789995000000.0,
      "text": "longer"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043366679.2922,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000 M design/x.md\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a deleted file",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043367690.2705,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 D a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a file removed from the index",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "a\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043368870.1658,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000D  a.txt\u0000?? a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a staged rename out of design",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/design": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "a"
     },
     "/private/tmp/turns-rec/p/x.md": {
      "mtimeMs": 1789995000000.0,
      "text": "some longer text\nsome longer text\nsome longer text\nsome longer text\nsome longer text\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043370253.411,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000R  x.md\u0000design/x.md\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a new file the settings allow",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"settings\": {\"allow_new_globs\": [\"docs/*\"]}, \"projects\": {}}"
     },
     "/private/tmp/turns-rec/p/docs": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "a\n"
     },
     "/private/tmp/turns-rec/p/docs/n.md": {
      "mtimeMs": 1789995000000.0,
      "text": "n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043371489.0166,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000?? docs/n.md\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: an allowed new file that is too big",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"settings\": {\"allow_new_globs\": [\"docs/*\"], \"max_new_file_bytes\": 10}}"
     },
     "/private/tmp/turns-rec/p/docs": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "a\n"
     },
     "/private/tmp/turns-rec/p/docs/n.md": {
      "mtimeMs": 1789995000000.0,
      "text": "nnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnnn"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043373196.0525,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000?? docs/n.md\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] nothing to commit: held back 1: docs/n.md (new file over 10 bytes)\n"
    },
    "started": [],
    "worker": "nothing"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: too many files",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"settings\": {\"max_files\": 1}}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/b.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "longer"
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043374131.8865,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000 M b.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: 2 changed files exceed max_files 1\n"
    },
    "started": [],
    "worker": "skipped"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: an invalid setting keeps its default",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"settings\": {\"max_files\": 0, \"enabled\": \"maybe\", \"exclude_globs\": [1], \"unknown\": 1}}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043375015.8835,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: switched off for the machine",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"settings\": {\"enabled\": false}}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043376564.0142,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: disabled machine-wide (setting enabled = off)\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: switched off with a word",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"settings\": {\"enabled\": \"off\"}}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043377103.988,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: disabled machine-wide (setting enabled = off)\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: paused",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"projects\": {\"/private/tmp/turns-rec/p\": {\"pause\": {\"by\": \"agent x\", \"reason\": \"a secret file\", \"at\": 1789999900, \"until\": 1790003000, \"session\": \"\", \"until_session_end\": false}}}}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043377739.8665,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: paused by agent x at 2026-09-21T14:11:40+0000 until 2026-09-21T15:03:20+0000, 50 min left: a secret file\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: paused until the session ends",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"projects\": {\"/private/tmp/turns-rec/p\": {\"pause\": {\"by\": \"agent x\", \"reason\": \"a secret file\", \"at\": 1789999900, \"until\": 1790003000, \"session\": \"\", \"until_session_end\": true}}}}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043378136.9087,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: paused by agent x at 2026-09-21T14:11:40+0000 until 2026-09-21T15:03:20+0000 (or when its session ends), 50 min left: a secret file\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a pause that is over",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"projects\": {\"/private/tmp/turns-rec/p\": {\"pause\": {\"by\": \"agent x\", \"reason\": \"a secret file\", \"at\": 1789999900, \"until\": 1790000000, \"session\": \"\", \"until_session_end\": false}}}}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043378497.8804,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a pause of another project",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"projects\": {\"/elsewhere\": {\"pause\": {\"by\": \"agent x\", \"reason\": \"a secret file\", \"at\": 1789999900, \"until\": 1790003000, \"session\": \"\", \"until_session_end\": false}}}}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043380026.0427,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: opted out",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"projects\": {\"/private/tmp/turns-rec/p\": {\"opt_out\": {\"by\": \"owner\", \"reason\": \"no\", \"at\": 1789999991}}}}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043381219.2932,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: opted out by owner at 2026-09-21T14:13:11+0000: no\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: the opt-out file",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.no-auto-commit": {
      "mtimeMs": 1789995000000.0,
      "text": ""
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043381632.1743,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000?? .no-auto-commit\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: opted out by the .no-auto-commit file at the repo root\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a store that is not JSON",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043382062.6233,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: settings store unreadable: auto-commit-settings.json is not valid JSON\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a store that is a list",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "[]"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043382464.1477,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: settings store unreadable: auto-commit-settings.json does not hold a JSON object\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a store that is a bad section",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"projects\": 3}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043382892.9033,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: settings store unreadable: auto-commit-settings.json has a malformed settings or projects section\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: no janitor data folder",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
    },
    "change": {
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043383413.2378,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: the kill switch",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/janitor-control": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/janitor-control/kill-switch.flag": {
      "mtimeMs": 1789995000000.0,
      "text": "x"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043383915.0396,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: no repository",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: not inside a git repository\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a session in a subfolder",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/p/sub",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p/sub",
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/sub": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/sub/x.txt": {
      "mtimeMs": 1789995000000.0,
      "text": ""
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043384814.1167,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000?? sub/x.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: while a subagent runs",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl",
     "background_tasks": [
      {
       "id": "a1",
       "type": "subagent",
       "status": "running",
       "description": "d",
       "agent_type": "general-purpose"
      }
     ]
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043385779.361,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: 1 background task(s) may still be writing: subagent general-purpose\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: while a workflow and a teammate runs",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl",
     "background_tasks": [
      {
       "type": "Workflow",
       "name": "w"
      },
      {
       "type": "teammate",
       "id": "t9"
      }
     ]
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043386335.277,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: 2 background task(s) may still be writing: workflow w, teammate t9\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: while a git shell runs",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl",
     "background_tasks": [
      {
       "id": "b77",
       "type": "shell",
       "status": "running",
       "description": "d",
       "command": "cd x && git push"
      }
     ]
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043386942.877,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: 1 background task(s) may still be writing: shell task running git or publish.py\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: while publish.py runs",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl",
     "background_tasks": [
      {
       "id": "b77",
       "type": "shell",
       "status": "running",
       "description": "d",
       "command": "uv run scripts/publish.py"
      }
     ]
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043387736.6833,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: 1 background task(s) may still be writing: shell task running git or publish.py\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: while another shell runs",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl",
     "background_tasks": [
      {
       "id": "b77",
       "type": "shell",
       "status": "running",
       "description": "d",
       "command": "npm run dev"
      }
     ]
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043388416.8044,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: while a digital shell runs",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl",
     "background_tasks": [
      {
       "id": "b77",
       "type": "shell",
       "status": "running",
       "description": "d",
       "command": "legit thing"
      }
     ]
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043389699.48,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a subagent that waits for its shell",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl",
     "background_tasks": [
      {
       "id": "b77",
       "type": "shell",
       "status": "running",
       "description": "d",
       "command": "npm run dev"
      }
     ]
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab/subagents": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab/subagents/agent-z1.jsonl": {
      "mtimeMs": 1789999940000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"x\"}}\n{\"toolUseResult\":{\"backgroundTaskId\":\"b77\"}}\n"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043391318.4788,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: 1 subagent(s) waiting on their own shell may still be writing: agent-z1\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a subagent of a workflow that waits for its shell",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl",
     "background_tasks": [
      {
       "id": "b77",
       "type": "shell",
       "status": "running",
       "description": "d",
       "command": "npm run dev"
      }
     ]
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab/subagents": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab/subagents/workflows": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab/subagents/workflows/wf_1": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab/subagents/workflows/wf_1/agent-z2.jsonl": {
      "mtimeMs": 1789999940000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"x\"}}\n{\"toolUseResult\":{\"backgroundTaskId\":\"b77\"}}\n"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043392356.0159,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: 1 subagent(s) waiting on their own shell may still be writing: agent-z2\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a subagent that waited hours ago",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl",
     "background_tasks": [
      {
       "id": "b77",
       "type": "shell",
       "status": "running",
       "description": "d",
       "command": "npm run dev"
      }
     ]
    },
    "change": {
     "/private/tmp/turns-rec/h/.claude": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab/subagents": {
      "dir": true
     },
     "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab/subagents/agent-z1.jsonl": {
      "mtimeMs": 1789992000000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"x\"}}\n{\"toolUseResult\":{\"backgroundTaskId\":\"b77\"}}\n"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043393229.042,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: no task list, a live agent",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false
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
     "/private/tmp/turns-rec/p/.janitor": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.janitor/state": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": {
      "mtimeMs": 1789995000000.0,
      "text": "[{\"agentId\": \"z3\", \"description\": \"worker\", \"ts\": 1789999950, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"/private/tmp/turns-rec/x/subagents\"}]"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043395136.421,
      "text": "ref: refs/heads/main\n"
     },
     "/private/tmp/turns-rec/x/subagents": {
      "dir": true
     },
     "/private/tmp/turns-rec/x/subagents/deep": {
      "dir": true
     },
     "/private/tmp/turns-rec/x/subagents/deep/agent-z3.jsonl": {
      "mtimeMs": 1789999970000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"x\"}}\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000?? .janitor/state/pending-agents.json\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: 1 agent(s) may still be writing: worker\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: no task list, an agent that waits for a tool",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false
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
     "/private/tmp/turns-rec/p/.janitor": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.janitor/state": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": {
      "mtimeMs": 1789995000000.0,
      "text": "[{\"agentId\": \"z3\", \"description\": \"worker\", \"ts\": 1789999950, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"/private/tmp/turns-rec/x/subagents\"}]"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043395660.4492,
      "text": "ref: refs/heads/main\n"
     },
     "/private/tmp/turns-rec/x/subagents": {
      "dir": true
     },
     "/private/tmp/turns-rec/x/subagents/deep": {
      "dir": true
     },
     "/private/tmp/turns-rec/x/subagents/deep/agent-z3.jsonl": {
      "mtimeMs": 1789999100000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"x\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"tool_use\", \"id\": \"t1\", \"name\": \"Bash\", \"input\": {}}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000?? .janitor/state/pending-agents.json\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: 1 agent(s) may still be writing: worker\n"
    },
    "started": []
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: no task list, a quiet agent",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false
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
     "/private/tmp/turns-rec/p/.janitor": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.janitor/state": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": {
      "mtimeMs": 1789995000000.0,
      "text": "[{\"agentId\": \"z3\", \"description\": \"worker\", \"ts\": 1789999950, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"/private/tmp/turns-rec/x/subagents\"}]"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043396078.501,
      "text": "ref: refs/heads/main\n"
     },
     "/private/tmp/turns-rec/x/subagents": {
      "dir": true
     },
     "/private/tmp/turns-rec/x/subagents/deep": {
      "dir": true
     },
     "/private/tmp/turns-rec/x/subagents/deep/agent-z3.jsonl": {
      "mtimeMs": 1789999100000.0,
      "text": "{\"type\": \"user\", \"message\": {\"role\": \"user\", \"content\": \"x\"}}\n{\"type\": \"assistant\", \"uuid\": \"u-m1\", \"message\": {\"id\": \"m1\", \"role\": \"assistant\", \"content\": [{\"type\": \"text\", \"text\": \"done\"}], \"usage\": {\"input_tokens\": 10, \"output_tokens\": 5, \"cache_read_input_tokens\": 100, \"cache_creation_input_tokens\": 20}}}\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000?? .janitor/state/pending-agents.json\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/p",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: with MERGE_HEAD",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043397520.7007,
      "text": "ref: refs/heads/main\n"
     },
     "/private/tmp/turns-rec/p/.git/MERGE_HEAD": {
      "mtimeMs": 1789995000000.0,
      "text": "x"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: a git operation is in progress (MERGE_HEAD)\n"
    },
    "started": [],
    "worker": "skipped"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: with CHERRY_PICK_HEAD",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/CHERRY_PICK_HEAD": {
      "mtimeMs": 1789995000000.0,
      "text": "x"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043398284.9265,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: a git operation is in progress (CHERRY_PICK_HEAD)\n"
    },
    "started": [],
    "worker": "skipped"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: with rebase-merge/head-name",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/rebase-merge": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043399160.3582,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: a git operation is in progress (rebase-merge)\n"
    },
    "started": [],
    "worker": "skipped"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: with sequencer/todo",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/sequencer": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043399993.0205,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: a git operation is in progress (sequencer)\n"
    },
    "started": [],
    "worker": "skipped"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: with an index lock",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/index.lock": {
      "mtimeMs": 1789995000000.0,
      "text": ""
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043400591.2078,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: another git write holds index.lock\n"
    },
    "started": [],
    "worker": "skipped"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a detached HEAD",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043401551.1038,
      "text": "b845d4f2dd41bf733409ae06ac4cf5a6f5871311\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## HEAD (no branch)\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: detached HEAD\n"
    },
    "started": [],
    "worker": "skipped"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a branch without a commit",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "a"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043402361.852,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## No commits yet on main\u0000A  a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: the branch has no commit yet\n"
    },
    "started": [],
    "worker": "skipped"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a protected branch",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/auto-commit-settings.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{\"settings\": {\"protected_branches\": [\"main\"]}}"
     },
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043403258.4678,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: branch main is protected (setting protected_branches)\n"
    },
    "started": [],
    "worker": "skipped"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: an unmerged file",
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
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1798043404553.8354,
      "text": "<<<<<<< HEAD\nmain\n=======\nside\n>>>>>>> side\n"
     },
     "/private/tmp/turns-rec/p/.git/ORIG_HEAD": {
      "mtimeMs": 1798043404532.6843,
      "text": "5431957d03140496007d06bad0c47767c1ee269d\n"
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043404455.7322,
      "text": "ref: refs/heads/main\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/p",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## main\u0000UU a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/logs/auto-commit.log": "[2026-09-21T14:13:20+0000] [s:5e551011] skipped: 1 unmerged path(s)\n"
    },
    "started": [],
    "worker": "skipped"
   }
  ]
 },
 {
  "event": "Stop",
  "name": "commit: a linked worktree",
  "env": {
   "HOME": "/private/tmp/turns-rec/h"
  },
  "project": "/private/tmp/turns-rec/x/tree",
  "runs": [
   {
    "now": 1790000000,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/x/tree",
     "hook_event_name": "Stop",
     "stop_hook_active": false,
     "background_tasks": []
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
     "/private/tmp/turns-rec/p/.git": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "a\n"
     },
     "/private/tmp/turns-rec/p/.git/worktrees": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git/HEAD": {
      "mtimeMs": 1798043405471.1372,
      "text": "ref: refs/heads/main\n"
     },
     "/private/tmp/turns-rec/p/.git/worktrees/tree": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.git/worktrees/tree/HEAD": {
      "mtimeMs": 1798043405577.5288,
      "text": "ref: refs/heads/wt\n"
     },
     "/private/tmp/turns-rec/x/tree": {
      "dir": true
     },
     "/private/tmp/turns-rec/x/tree/a.txt": {
      "mtimeMs": 1789995000000.0,
      "text": "changed"
     },
     "/private/tmp/turns-rec/x/tree/.git": {
      "mtimeMs": 1798043405577.0137,
      "text": "gitdir: /private/tmp/turns-rec/p/.git/worktrees/tree\n"
     }
    },
    "git": [
     {
      "args": [
       "--literal-pathspecs",
       "-C",
       "/private/tmp/turns-rec/x/tree",
       "status",
       "--porcelain=v1",
       "-z",
       "--branch",
       "--untracked-files=all",
       "--ignore-submodules=all"
      ],
      "exitCode": 0,
      "stdout": "## wt\u0000 M a.txt\u0000"
     }
    ],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": [
     [
      "/opt/homebrew/bin/uv",
      "run",
      "--script",
      "--quiet",
      "/private/tmp/turns-rec/root/scripts/auto_commit_cli.py",
      "run",
      "--root",
      "/private/tmp/turns-rec/x/tree",
      "--session",
      "5e551011-aaaa-4bbb-8ccc-0123456789ab"
     ]
    ],
    "worker": "committed"
   }
  ]
 }
]
