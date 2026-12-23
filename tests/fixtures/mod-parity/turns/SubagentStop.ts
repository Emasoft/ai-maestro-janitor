// Recorded by scripts_dev/record-turns.py from the Python hooks (TRDD-HYHUEHDK). Never edited by hand.
export default [
 {
  "event": "SubagentStop",
  "name": "stop: a known agent",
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
     "hook_event_name": "SubagentStop",
     "agent_id": "a1"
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
      "text": "[{\"agentId\": \"a1\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}, {\"agentId\": \"a2\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 1, \"transcript\": \"\", \"agentDir\": \"\"}]"
     }
    },
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {
     "/private/tmp/turns-rec/p/.janitor/state/pending-agents.json": "[{\"agentId\": \"a2\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 1, \"lastNudge\": 0, \"transcript\": \"\", \"agentDir\": \"\", \"stopped\": false}]"
    },
    "started": []
   }
  ]
 },
 {
  "event": "SubagentStop",
  "name": "stop: an unknown agent writes nothing",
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
     "hook_event_name": "SubagentStop",
     "agent_id": "zz"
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
      "text": "[{\"agentId\": \"a1\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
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
  "event": "SubagentStop",
  "name": "stop: no id",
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
     "hook_event_name": "SubagentStop"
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
      "text": "[{\"agentId\": \"a1\", \"description\": \"w\", \"ts\": 1789999900, \"nudges\": 0, \"transcript\": \"\", \"agentDir\": \"\"}]"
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
  "event": "SubagentStop",
  "name": "stop: no manifest",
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
     "hook_event_name": "SubagentStop",
     "agent_id": "a1"
    },
    "change": {},
    "git": [],
    "memgrep": [],
    "answer": {},
    "written": {},
    "started": []
   }
  ]
 }
]
