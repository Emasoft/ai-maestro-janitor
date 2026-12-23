// Recorded by scripts_dev/record-turns.py from the Python hooks (TRDD-HYHUEHDK). Never edited by hand.
export default [
 {
  "event": "SubagentStart",
  "name": "start: an agent",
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
     "hook_event_name": "SubagentStart",
     "agent_id": "a1",
     "agent_type": "general-purpose",
     "transcript_path": "/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab.jsonl"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": "[{\"agentId\": \"a1\", \"description\": \"general-purpose\", \"ts\": 1790000000, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"/private/tmp/turns-rec/h/.claude/projects/slug/5e551011-aaaa-4bbb-8ccc-0123456789ab/subagents\"}]"
    },
    "started": []
   }
  ]
 },
 {
  "event": "SubagentStart",
  "name": "start: its own transcript",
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
     "hook_event_name": "SubagentStart",
     "agent_id": "a1",
     "agent_type": "Explore",
     "transcript_path": "/private/tmp/turns-rec/h/x/agent-a1.jsonl"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": "[{\"agentId\": \"a1\", \"description\": \"Explore\", \"ts\": 1790000000, \"nudges\": 0, \"transcript\": \"/private/tmp/turns-rec/h/x/agent-a1.jsonl\", \"agentDir\": \"\"}]"
    },
    "started": []
   }
  ]
 },
 {
  "event": "SubagentStart",
  "name": "start: a description and no type",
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
     "hook_event_name": "SubagentStart",
     "agent_id": " a1 ",
     "agent_type": "",
     "description": "\u00e9 dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": "[{\"agentId\": \"a1\", \"description\": \"\u00e9 dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd\", \"ts\": 1790000000, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
    },
    "started": []
   }
  ]
 },
 {
  "event": "SubagentStart",
  "name": "start: no id",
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
     "hook_event_name": "SubagentStart",
     "agent_id": "",
     "agent_type": "x"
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
  "event": "SubagentStart",
  "name": "start: two agents, one twice",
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
     "hook_event_name": "SubagentStart",
     "agent_id": "a1",
     "agent_type": "x"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": "[{\"agentId\": \"a1\", \"description\": \"x\", \"ts\": 1790000000, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
    },
    "started": []
   },
   {
    "now": 1790000010,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "SubagentStart",
     "agent_id": "a2",
     "agent_type": "y"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": "[{\"agentId\": \"a1\", \"description\": \"x\", \"ts\": 1790000000, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a2\", \"description\": \"y\", \"ts\": 1790000010, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
    },
    "started": []
   },
   {
    "now": 1790000020,
    "payload": {
     "session_id": "5e551011-aaaa-4bbb-8ccc-0123456789ab",
     "cwd": "/private/tmp/turns-rec/p",
     "hook_event_name": "SubagentStart",
     "agent_id": "a1",
     "agent_type": "z"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": "[{\"agentId\": \"a2\", \"description\": \"y\", \"ts\": 1790000010, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a1\", \"description\": \"z\", \"ts\": 1790000020, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
    },
    "started": []
   }
  ]
 },
 {
  "event": "SubagentStart",
  "name": "start: old, spent and broken entries go",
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
     "hook_event_name": "SubagentStart",
     "agent_id": "new",
     "agent_type": "x"
    },
    "change": {
     "/private/tmp/turns-rec/p/.janitor": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": {
      "mtimeMs": 1789995000000.0,
      "text": "[{\"agentId\": \"week\", \"description\": \"w\", \"ts\": 1789308800, \"nudges\": 1, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"ghost\", \"description\": \"w\", \"ts\": 1789996000, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"nudged\", \"description\": \"w\", \"ts\": 1789996000, \"nudges\": 1, \"transcript\": \"\", \"agentDir\": \"\", \"lastNudge\": 1789999991}, {\"agentId\": \"spent\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 3, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"odd\", \"description\": \"w\", \"ts\": 1789999995, \"nudges\": \"x\", \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": true}, {\"agentId\": \"floaty\", \"description\": \"w\", \"ts\": 1.5, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": "[{\"agentId\": \"nudged\", \"description\": \"w\", \"ts\": 1789996000, \"nudges\": 1, \"lastNudge\": 1789999991, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"odd\", \"description\": \"w\", \"ts\": 1789999995, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": true}, {\"agentId\": \"new\", \"description\": \"x\", \"ts\": 1790000000, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
    },
    "started": []
   }
  ]
 },
 {
  "event": "SubagentStart",
  "name": "start: a broken manifest starts anew",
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
     "hook_event_name": "SubagentStart",
     "agent_id": "a1",
     "agent_type": "x"
    },
    "change": {
     "/private/tmp/turns-rec/p/.janitor": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": {
      "mtimeMs": 1789995000000.0,
      "text": "{broken"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": "[{\"agentId\": \"a1\", \"description\": \"x\", \"ts\": 1790000000, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
    },
    "started": []
   }
  ]
 },
 {
  "event": "SubagentStart",
  "name": "start: the newest fifty stay",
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
     "hook_event_name": "SubagentStart",
     "agent_id": "new",
     "agent_type": "x"
    },
    "change": {
     "/private/tmp/turns-rec/p/.janitor": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state": {
      "dir": true
     },
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": {
      "mtimeMs": 1789995000000.0,
      "text": "[{\"agentId\": \"a0\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a1\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a2\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a3\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a4\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a5\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a6\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a7\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a8\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a9\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a10\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a11\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a12\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a13\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a14\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a15\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a16\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a17\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a18\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a19\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a20\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a21\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a22\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a23\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a24\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a25\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a26\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a27\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a28\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a29\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a30\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a31\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a32\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a33\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a34\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a35\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a36\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a37\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a38\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a39\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a40\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a41\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a42\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a43\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a44\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a45\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a46\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a47\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a48\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a49\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": "[{\"agentId\": \"a1\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a2\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a3\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a4\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a5\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a6\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a7\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a8\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a9\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a10\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a11\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a12\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a13\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a14\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a15\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a16\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a17\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a18\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a19\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a20\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a21\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a22\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a23\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a24\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a25\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a26\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a27\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a28\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a29\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a30\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a31\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a32\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a33\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a34\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a35\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a36\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a37\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a38\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a39\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a40\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a41\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a42\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a43\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a44\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a45\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a46\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a47\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a48\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"a49\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}, {\"agentId\": \"new\", \"description\": \"x\", \"ts\": 1790000000, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
    },
    "started": []
   }
  ]
 }
]
