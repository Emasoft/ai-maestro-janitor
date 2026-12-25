/** The options of the guards, named as their CLAUDE_PLUGIN_OPTION_ variable; the lower-case form is the userConfig key, where there is one. */
export type Option =
  | "PRE_BASH_SAFETY_ENABLED" | "PRE_BASH_SAFETY_ALLOW_OVERRIDE"
  | "WIKIMEM_WRITE_PATH_ENFORCED" | "AGENT_GENERATOR_GUARD_ENABLED" | "PUBLISH_LOCK_MAX_AGE_S"
  | "PKG_MANAGER_MIN_RELEASE_AGE_MINUTES" | "PKG_MANAGER_HOOK_ALLOW_USER_OVERRIDE"
  | "TOKEN_BUDGET_ENABLED" | "TOKEN_BUDGET_TURN_OUTPUT_HARD" | "TOKEN_BUDGET_TURN_CACHE_CREATION_HARD" | "TOKEN_BUDGET_ENFORCE" | "TOKEN_BUDGET_REPEAT_S"
  | "RELEASE_AGE_GUARD_ENABLED" | "RELEASE_AGE_OBSERVATION_MINUTES" | "RELEASE_AGE_HOOK_ALLOW_USER_OVERRIDE" | "RELEASE_AGE_REGISTRY_BASE"
  | "POST_EDIT_SAFETY_ENABLED" | "MEMORY_CORRECTION_ADVISORY" | "WIKIMEM_LINT_ON_EDIT"
  | "POST_MCP_SANITIZER_ENABLED" | "POST_MCP_SANITIZER_STRIP"
  | "WORKTREE_TWIG_ENABLED"

export type Variable = "HOME" | "PATH" | "MEMGREP_BIN" | "GH_ISSUES_MONITOR_STATE_DIR" | "JANITOR_GLOBAL_STATE_DIR" | "XDG_STATE_HOME"
export type Ran = { exitCode: number; stdout: string; stderr: string }
export type Stat = { kind: "file" | "dir" | "other"; size: number; real: string | undefined }

/** What a guard may ask of the host. register.ts answers from the mods API, a test from a table. */
export type Io = {
  /** The option's text; undefined when neither the variable nor the plugin configuration sets it. */
  option(name: Option): Promise<string | undefined>
  variable(name: Variable): Promise<string | undefined>
  /** The plugin's own folder. */
  plugin: string
  /** The session's project root. */
  root(): Promise<string>
  /** Milliseconds since the epoch. */
  now(): Promise<number>
  /** Rejects when the file is missing or cannot be read. */
  read(path: string, offset?: number, length?: number): Promise<string>
  /** Null when nothing is there, or it may not be looked at. */
  stat(path: string): Promise<Stat | null>
  /** Names of the plain files in a folder; empty when there is no such folder. */
  files(folder: string): Promise<string[]>
  write(path: string, text: string): Promise<void>
  rename(from: string, to: string): Promise<void>
  run(argv: readonly string[], init?: { stdin?: string; timeoutMs?: number; env?: Record<string, string> }): Promise<Ran>
  /** The body of an answer with a 2xx status; null for any other. Rejects when the request fails. */
  fetch(url: string, headers: Record<string, string>, timeoutMs: number): Promise<string | null>
}

/** A tool call as a guard reads it. */
export type Call = { tool: string; input: Readonly<Record<string, unknown>> }

/** What a guard says about a call that has not run yet. */
export type Answer = { decision?: "ask" | "deny"; reason?: string; context?: string }

/** What a check says about a call that has run: a note for Claude, a text in place of the output, a line for the debug log. */
export type Note = { context?: string; output?: string; log?: string }

/** The text under `key`, "" when it is absent or no text. */
export const field = (input: Readonly<Record<string, unknown>>, key: string): string => { const v = input[key]; return typeof v === "string" ? v : "" }
