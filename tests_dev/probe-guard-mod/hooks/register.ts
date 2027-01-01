import type { Register } from "claude-code"
const OUT = "<repo>/tests_dev/probe-guard-mod/out/"
export const register: Register = on => {
  on("classic.PreToolUse", async ($, e, next) => {
    const cmd = e.tool === "Bash" ? String((e as { command?: unknown }).command) : ""
    const now = await $.clock.now()
    await $.fs.write(OUT + now + "-" + e.tool + ".json", JSON.stringify(e))
    if (cmd.includes("PROBE_DENY")) return { deny: "probe-guard-mod refused this" }
    return next(e)
  })
  on("classic.SubagentStop", async ($, e, next) => {
    await $.fs.write(OUT + "subagentstop.json", JSON.stringify(e)); return next(e)
  })
  on("classic.UserPromptSubmit", async ($, e, next) => {
    await $.fs.write(OUT + "prompt.json", JSON.stringify(e))
    const r = await next(e)
    return { ...r, additionalContext: [...(r.additionalContext ?? []), "The probe word is ZEBRA42."] }
  })
}
