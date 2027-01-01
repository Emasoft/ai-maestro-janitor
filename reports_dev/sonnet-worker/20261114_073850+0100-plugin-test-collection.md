# claude plugin test collection (TRDD-OD5Z90YL D8)

Method: scratch plugin /private/tmp/claude-501/DRIVE-Code-AI-MAESTRO-JANITOR-ai-maestro-janitor/167dc117-8a21-4d7d-ac54-c17cb44daeaa/scratchpad/collect (plugin.json copied, hooks.json modules [./m/register.ts], 7 candidate files each with one passing test named for its file). Load 1-min 4.6 at run. Ran once: claude plugin test /private/tmp/claude-501/DRIVE-Code-AI-MAESTRO-JANITOR-ai-maestro-janitor/167dc117-8a21-4d7d-ac54-c17cb44daeaa/scratchpad/collect. Full output: /private/tmp/claude-501/DRIVE-Code-AI-MAESTRO-JANITOR-ai-maestro-janitor/167dc117-8a21-4d7d-ac54-c17cb44daeaa/scratchpad/test-out.txt.

## Result (exit=0)
| file | collected+run |
|---|---|
| hooks/m/tests/a.test.ts | YES |
| hooks/m/tests/b.spec.ts | NO |
| hooks/m/tests/c.ts (has test()) | NO |
| hooks/m/tests/d.load.ts | NO |
| hooks/m/tests/sub/e.test.ts | YES |
| hooks/m/f.test.ts (outside tests/) | YES |
| hooks/m/fixtures/g.test.ts | YES |

Output: 4 pass, 0 fail, 'Ran 4 tests across 4 files. [0.13s]', exit 0.

## Findings
- Rule = every *.test.ts / *.test.tsx anywhere under dir, recursive; tests/ folder irrelevant (f, g collected). No fixtures/ exclusion.
- .spec.ts, plain .ts, .load.ts NOT collected (never run, no error/warning printed).
- Plain .ts with test() call (c.ts) not treated as test: helper .ts files are not collected. A helper imported by a test: not separately run (c.ts-evidence; import case not separately run).
- Tests import from 'claude-code/testing' (works in scratch dir).
- --help documents it: 'Runs every *.test.ts and *.test.tsx under dir, each file in a child of this binary, in an environment like the one the mod's hooks run in. A test file imports its kit from 'claude-code/testing'. Exits 1 when a test fails.' Usage: claude plugin test [dir]; options only -h. NO filter flag. Help capture: /private/tmp/claude-501/DRIVE-Code-AI-MAESTRO-JANITOR-ai-maestro-janitor/167dc117-8a21-4d7d-ac54-c17cb44daeaa/scratchpad/help.txt.
- Implication: a *.load.ts file is not collected by plugin test; a *.test.ts under fixtures/ or the mod root WOULD be run (fixtures must not be named *.test.ts).
