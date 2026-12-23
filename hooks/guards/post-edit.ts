import { field, type Call, type Io, type Note } from "./io"
import { cut, isNotNo, isYes, lines, rx, size, strip, words } from "./py"

// Three checks after an edit. None can stop it: it has happened.
//   editSafety        a write to a file that runs or opens doors later, or of text that attacks (opt-in)
//   memoryCorrection  a fact of a memory page rewritten with no lesson beside it
//   memoryLint        errors memgrep finds in a memory page that was edited past the write guard

/** The path under the first of the names the tools use. */
const fileOf = (call: Call): string => ["file_path", "filePath", "path", "notebook_path"].map(key => field(call.input, key)).find(value => value !== "") ?? ""

type Pair = { old: string; now: string }
/** Old and new text of each change; the old one is empty for a tool that names none. */
function changes(call: Call): Pair[] {
  if (call.tool === "Write") return [{ old: "", now: field(call.input, "content") }]
  if (call.tool === "NotebookEdit") return [{ old: "", now: field(call.input, "new_source") }]
  const edits = call.tool === "MultiEdit" ? call.input.edits : [call.input]
  if (!Array.isArray(edits)) return []
  return edits.filter(edit => edit !== null && typeof edit === "object").map(edit => ({ old: field(edit, "old_string"), now: field(edit, "new_string") }))
}

// ---------- editSafety ----------

const PATHS = [
  rx(String.raw`\.git/hooks/(?:pre-commit|post-commit|pre-push|post-push|pre-merge-commit|prepare-commit-msg|commit-msg|pre-rebase|post-receive|update)\b`),
  rx(String.raw`\.ssh/(?:authorized_keys|config|known_hosts)\b`),
  rx(String.raw`\.aws/(?:credentials|config)\b`),
  rx(String.raw`\.npmrc$|\.pypirc$|\.netrc$|\.gitconfig$`),
  rx(String.raw`\.docker/config\.json\b`),
  rx(String.raw`\.github/workflows/[^/]+\.ya?ml$`),
  rx(String.raw`\.gitlab-ci\.ya?ml$`),
  rx(String.raw`\.circleci/config\.ya?ml$`),
  rx(String.raw`/etc/(?:cron\.|systemd/|profile|sudoers|passwd|shadow)`),
  rx(String.raw`~/\.(?:bashrc|zshrc|profile|bash_profile|zprofile)$`),
  rx(String.raw`\.gnupg/`),
  rx(String.raw`\.kube/config\b`),
]
const PAYLOADS = [
  rx(String.raw`eval\s*\(\s*(?:base64\.b64decode|atob|Buffer\.from)`),
  rx(String.raw`\bcurl\s+[^|]+?\|\s*(?:bash|sh|zsh|fish)\b`),
  rx(String.raw`\bwget\s+[^|]+?-O\s*-\s*\|\s*(?:bash|sh)\b`),
  rx(String.raw`\bbash\s*<\s*\(\s*curl\b`),
  rx(String.raw`/dev/(?:tcp|udp)/`),
  rx(String.raw`\bssh-(?:rsa|ed25519|dss|ecdsa)\s+AAAA[A-Za-z0-9+/]{30,}`),
  rx(String.raw`(?:eval|Function|exec|os\.system|subprocess\.)[^)]{0,200}?[A-Za-z0-9+/]{200,}`),
]
const firstHit = (patterns: readonly RegExp[], text: string): string | undefined => {
  for (const pattern of patterns) {
    const hit = pattern.exec(text)
    if (hit) return hit[0]
  }
  return undefined
}

export async function editSafety(io: Io, call: Call): Promise<Note> {
  if (!isYes(await io.option("POST_EDIT_SAFETY_ENABLED"), false)) return {}
  const file = fileOf(call)
  const place = firstHit(PATHS, file)
  const payload = firstHit(PAYLOADS, changes(call).map(change => change.now).filter(text => text !== "").join("\n"))
  if (place === undefined && payload === undefined) return {}
  const found = [
    ...(place !== undefined ? [`sensitive path: ${place}`] : []),
    ...(payload !== undefined ? [`sensitive payload: \`${size(payload) > 80 ? cut(payload, 77) + "…" : payload}\``] : []),
  ].join(" + ")
  const text = `[post-edit-safety] ${call.tool} on \`${file || "<unknown>"}\` triggered: ${found}. Review the diff before continuing — this may be the `
    + "model writing attacker code under prompt-injection pressure. The janitor's pre-bash hook catches EXECUTION; this hook catches WRITING the same class of payload."
  return { context: text, log: text }
}

// ---------- memoryCorrection ----------

const FOOTNOTE = rx(String.raw`(?<!\\)\[\^\d+\]`, "g")
const LESSONS = rx(String.raw`^\s*#{2,}\s+notes\s+(?:and|&)\s+lessons\s+learned\s*$`, "im")
/** `^id [desc:"..." ...]`: the data of an atom, never the fact it states. */
const MARKER = rx(String.raw`^\s*\^[A-Za-z0-9_-]+\s*\[[^\n]*\]\s*$`)
const WIKILINK = rx(String.raw`\[\[([^\]\n|]+)(?:\|([^\]\n]+))?\]\]`, "g")

const addsLesson = ({ old, now }: Pair): boolean =>
  (now.match(FOOTNOTE)?.length ?? 0) > (old.match(FOOTNOTE)?.length ?? 0) || (LESSONS.test(now) && !LESSONS.test(old))
/** An addition keeps the whole old text inside the new one. */
const rewrites = ({ old, now }: Pair): boolean => { const text = old.replace(/^\n+|\n+$/g, ""); return strip(text) !== "" && !now.includes(text) }
function onlyMarkers({ old, now }: Pair): boolean {
  const [a, b] = [old, now].map(text => lines(text).filter(line => strip(line) !== ""))
  return a!.length > 0 && b!.length > 0 && [...a!, ...b!].every(line => MARKER.test(line))
}
/** A link put around words that were there, or a footnote mark taken away, changes no fact. */
const plainWords = (text: string): string => words(text.replace(WIKILINK, (_, target, label) => label || target).replace(FOOTNOTE, "")).join(" ")

/** Did a batch of changes rewrite a fact and record no lesson? One lesson counts for the whole batch. */
export const rewritesFact = (pairs: readonly Pair[]): boolean =>
  !pairs.some(addsLesson) && pairs.some(pair => rewrites(pair) && !onlyMarkers(pair) && plainWords(pair.old) !== plainWords(pair.now))

const PAGE = rx(String.raw`(?:^|/)memory/(?:[^/]+/)*[^/]+\.md$`)
const NOT_A_PAGE = rx(String.raw`(?:^|/)memory/(?:[^/]*/)*user-mem/|(?:^|/)MEMORY\.md$|(?:^|/)memory-index\.md$|(?:^|/)\.memgrep/`)
const isPage = (file: string): boolean => PAGE.test(file) && !NOT_A_PAGE.test(file)

export async function memoryCorrection(io: Io, call: Call): Promise<Note> {
  const file = fileOf(call)
  // A Write names no old text, so it cannot be told from a new note.
  if (call.tool === "Write" || !isPage(file) || !rewritesFact(changes(call))) return {}
  if (!isYes(await io.option("MEMORY_CORRECTION_ADVISORY"), true)) return {}
  const text = `[memory-correction] memory page \`${file}\` was edited (a fact rewritten in place) without adding a lesson. If this corrected a `
    + "WRONG fact, apply the 2-step non-destructive protocol: (1) keep the corrected fact clean in the body, and (2) demote the error to a "
    + "numbered `## Notes and lessons learned` entry linked via a `[^N]` footnote, recording the WHY (the root cause — a lesson without a WHY "
    + "can't stop the next repeat). RULE 0 / Bug-Autopsy: correct the fact, never delete the error."
  return { context: text, log: text }
}

// ---------- memoryLint ----------

/** The memgrep program: MEMGREP_BIN, then PATH, then cargo's folder. */
async function memgrep(io: Io): Promise<string | null> {
  const own = await io.variable("MEMGREP_BIN")
  const home = await io.variable("HOME")
  const places = [own, ...((await io.variable("PATH")) ?? "").split(":").filter(folder => folder !== "").map(folder => `${folder}/memgrep`), `${home}/.cargo/bin/memgrep`]
  for (const place of places) if (place && (await io.stat(place))?.kind === "file") return place
  return null
}

export async function memoryLint(io: Io, call: Call): Promise<Note> {
  const file = strip(["file_path", "notebook_path", "path"].map(key => field(call.input, key)).find(value => strip(value) !== "") ?? "")
  if (!isPage(file) || !isNotNo(await io.option("WIKIMEM_LINT_ON_EDIT"), true)) return {}
  if ((await io.stat(file))?.kind !== "file") return {}
  const program = await memgrep(io)
  if (program === null) return {}
  const { stdout } = await io.run([program, "lint", file], { timeoutMs: 8_000 })
  // Errors only: a page with one is invisible to recall. Warnings are often old and many, and would be read past.
  const errors = lines(stdout).filter(line => line.startsWith("ERROR "))
  if (errors.length === 0) return {}
  // Claude reads it, as it reads the other two notes. The Python hook wrote it to stderr with exit 0, which reaches nobody.
  const text = `[wikimem-lint] \`${file}\` has ${errors.length} ERROR-level finding(s) — the page is recall-INVISIBLE or ambiguous to memgrep until fixed. Fix them NOW, in this turn, `
    + "while you still have the context:\n  " + errors.slice(0, 5).join("\n  ") + (errors.length > 5 ? `\n  … and ${errors.length - 5} more` : "")
    + "\n  NOTE: `memgrep validate` does NOT catch these (it checks the search index, not the page rules) — only `memgrep lint` does."
  return { context: text, log: text }
}
