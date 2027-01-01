import { redact, redactText } from "../../hooks/secret-shield/patterns.ts"
// fake value, built at run time: about 30 of about 100 characters, then three dots
const v = "sk-" + "ant-api03-" + "Ab3dEf6hIj9kLm2nOp" + "..."
for (const [name, t] of [["bare", "x " + v], ["after-escape", "x\\n" + v]] as const)
  for (const [fn, f] of [["redact", redact], ["redactText", redactText]] as const) {
    const out = (f as (s: string) => any)(t)
    const s = typeof out === "string" ? out : out.text
    console.log(name, fn, s.includes("Ab3dEf6hIj9k") ? "VISIBLE" : "hidden")
  }
