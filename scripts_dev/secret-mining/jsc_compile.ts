// JavaScriptCore compile and ReDoS check of the catalog dedup keys (TRDD-UVOYC2V7); implements the TRDD-Q6LPJTPO
// acceptance ReDoS check. Run: bun <abs path> <dedup.jsonl> [--out <path>] | --self-check   (--out: write the keys,
// _jsc.md and the temporary batch file beside that path and leave the input file untouched; default rewrites in place)
//
// The shield runs on Bun (JavaScriptCore), not Python re, so every key is compiled with new RegExp after the
// Python/RE2-to-JS translations below, and each key that compiles, is category secret and has a permissive canonical
// license is timed on probes of 32 KB and 256 KB ending in a failing tail (min of 3 runs per probe and size, load
// average recorded). Each probe gets its own verdict and the key takes the worst; a key that is not ok gets one
// re-run in a fresh child once the load is low. The regexes come from untrusted repos and any one may be a ReDoS
// bomb: matching runs in a CHILD process that announces each key (S) and each timed run (P); the parent kills the
// child when a run overruns its timeout, records that key as timeout and restarts the child on the remaining keys, so
// one catastrophic regex is isolated exactly and cannot hang the run.
// LIMITS: probe synthesis is heuristic. Prefixes come from randexp samples of the regex source before each quantified
// atom (at most 6 atoms per key), group units from randexp samples of the group body; where randexp cannot build a
// sample the probe falls back to the empty prefix or is skipped (counted as fallbacks in _jsc.md), and a key whose
// every probe matches is "unprobed" (counted, never ok). An ok therefore means "no probe found a problem", not proof.
// Writes jsc_compiles, jsc_translated, jsc_error_kind, redos, redos_ms, redos_ms_32k, redos_ratio, redos_load1,
// redos_load1_first, redos_load_high, redos_first, redos_rerun, and a summary md. Prints counts only, never pattern text.

import * as fs from "node:fs";
import * as path from "node:path";
import { cpus, loadavg } from "node:os";
import { createHash } from "node:crypto";
import { translate, sample } from "./jsc_lib";

// Timeout per timed run, not per key: the child writes "S" when a key starts and "P" before every timed (or
// warm-up) re.test, the parent re-arms this timer on each, so a key with many finite probes never hits it and one
// catastrophic probe is killed after 2 s whatever else the key holds.
const TIMEOUT_MS = 2000;
const SLOW_MS = 100;
// A rule is ok below 2 ms at 256 KB, not 10: a quadratic rule at 9 ms on 256 KB costs 9 * 20^2 = about 3.6 s on a
// 5 MB input, so the floor under which growth is not measured has to stay low.
const OK_MS = 2;
const SIZES = [32768, 262144] as const;
const TAILS = ["!", "\n", "\u0000"];
const RUNS = 3;
// An 8x larger input (256 KB vs 32 KB) predicts 8x the time for a linear regex; 12 allows 1.5x for noise, and a
// quadratic one predicts 64x.
const LINEAR_TOLERANCE_RATIO = 12;
// synth-timeout: the child was killed before it finished probe synthesis (randexp stalled), so no regex was timed; it is
// ranked just below timeout and, being >= superlinear, goes through the re-run pass like the other non-ok verdicts
const VERDICT_RANK: Record<string, number> = { ok: 0, unprobed: 1, superlinear: 2, slow: 3, "synth-timeout": 4, timeout: 5, crash: 6 };
const MAX_ATOMS = 6;
const LOAD_POLL_MS = 30_000;
const LOAD_WAIT_MAX_MS = 20 * 60_000;
const BATCH = 200;
const PERMISSIVE = /^(MIT|Apache-2\.0|BSD|ISC)/;
const LOG_NAME = "jsc-child-stderr.log"; // child stderr, appended in the output directory

function lineCount(file: string): number {
  return fs.existsSync(file) ? fs.readFileSync(file, "utf8").split("\n").filter(Boolean).length : 0;
}

type Key = Record<string, any>;

function errorKind(msg: string): string {
  if (/group specifier|named|\\k/i.test(msg)) return "syntax-group-name";
  if (/lookbehind/i.test(msg)) return "syntax-lookbehind";
  if (/flag|modifier/i.test(msg)) return "syntax-inline-flag";
  if (/escape/i.test(msg)) return "syntax-escape";
  if (/class|range|bracket/i.test(msg)) return "syntax-class";
  if (/quantifier|repeat|nothing/i.test(msg)) return "syntax-quantifier";
  if (/paren/i.test(msg)) return "syntax-parenthesis";
  return "syntax-other";
}

type Atom = { start: number; end: number; depth: number; kind: "class" | "lit" | "esc" | "group"; text: string };
type Probe = { prefix: string; unit: string };

const QUANT = /^(?:[*+]|\{\d+,\d*\})/;

function atomsOf(src: string): Atom[] {
  // quantified atoms (class, dot, escape, literal char, group) with their source offset and paren depth
  const atoms: Atom[] = [];
  const stack: number[] = [];
  const push = (start: number, end: number, kind: Atom["kind"]) => {
    if (QUANT.test(src.slice(end, end + 12))) atoms.push({ start, end, depth: stack.length, kind, text: src.slice(start, end) });
  };
  let i = 0;
  while (i < src.length) {
    const c = src[i];
    if (c === "\\") {
      // \xHH, \uHHHH and \cX are ONE atom: counted as two characters the quantifier test fails on the hex digits and the
      // last digit would be taken for a quantified literal
      const rest = src.slice(i + 1, i + 6);
      const len = /^x[0-9a-fA-F]{2}/.test(rest) ? 4 : /^u[0-9a-fA-F]{4}/.test(rest) ? 6 : /^c[A-Za-z]/.test(rest) ? 3 : 2;
      push(i, i + len, "esc");
      i += len;
      continue;
    }
    if (c === "[") {
      let j = i + 1;
      if (src[j] === "^") j++;
      if (src[j] === "]") j++;
      while (j < src.length && src[j] !== "]") j += src[j] === "\\" ? 2 : 1;
      j++;
      push(i, j, "class");
      i = j;
      continue;
    }
    if (c === "(") { stack.push(i); i++; continue; }
    if (c === ")") {
      const s = stack.pop();
      i++;
      if (s !== undefined) {
        if (QUANT.test(src.slice(i, i + 12))) atoms.push({ start: s, end: i, depth: stack.length, kind: "group", text: src.slice(s, i) });
      }
      continue;
    }
    if ("|^$*+?{}".includes(c)) { i++; continue; }
    push(i, i + 1, c === "." ? "class" : "lit");
    i++;
  }
  return atoms.sort((a, b) => a.start - b.start);
}

function makeRng(seed: number): () => number {
  // mulberry32: seeded so a key gets the same samples on every run
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const POOL = ["a", "A", "0", "_", "-", ".", " ", "=", "/", "+", ":", "x", "\"", "\x27", "\\", "\t"];

function probesFor(re: RegExp, src: string, rng: () => number): { probes: Probe[]; fallbacks: number; atoms: number } {
  // Heuristic probe synthesis: for each quantified atom (first MAX_ATOMS) a unit that satisfies it, repeated after a
  // prefix sample that reaches the atom (src before the atom, open groups closed), plus the unprefixed unit; plus the
  // generic a and escaped-quote units. A prefix or group sample that randexp cannot build counts as a fallback.
  const flags = re.flags.replace(/[gy]/g, "");
  let fallbacks = 0;
  const probes = new Map<string, Probe>();
  const add = (prefix: string, unit: string) => { if (unit.length) probes.set(prefix + "\u0001" + unit, { prefix, unit }); };
  const allAtoms = atomsOf(src);
  for (const a of allAtoms.slice(0, MAX_ATOMS)) {
    let unit: string | null = null;
    if (a.kind === "group") {
      const head = /^\((\?(?::|<[A-Za-z_]\w*>))?/.exec(a.text)!;
      if (a.text.startsWith("(?") && !head[1]) continue; // lookaround or inline-flag group: no unit
      unit = sample(a.text.slice(head[0].length, -1), flags, rng);
      if (unit === null || unit === "") { fallbacks++; continue; }
    } else if (a.kind === "lit") {
      unit = a.text;
    } else {
      let cls = a.text;
      if (a.kind === "esc") {
        const e = a.text[1];
        if (!"dwsDWS".includes(e)) {
          const named: Record<string, string> = { n: "\n", r: "\r", t: "\t" };
          if (named[e] !== undefined) unit = named[e];
          else if (a.text.length > 2 && "xuc".includes(e)) unit = String.fromCharCode(e === "c" ? a.text.charCodeAt(2) % 32 : parseInt(a.text.slice(2), 16)); // \xHH \uHHHH \cX: the decoded character
          else if (!/[A-Za-z0-9]/.test(e)) unit = e;
          if (unit === null) continue; // backreference, boundary, unicode property: no unit
          cls = "";
        }
      }
      if (cls) {
        try {
          const t = new RegExp("^(?:" + cls + ")$", flags);
          unit = POOL.find((ch) => t.test(ch)) ?? null;
        } catch { unit = null; }
        if (unit === null) continue;
      }
    }
    let prefix = "";
    if (a.start > 0) {
      const psrc = src.slice(0, a.start) + ")".repeat(a.depth);
      let compiles = true;
      try { new RegExp(psrc, flags); } catch { compiles = false; }
      const s = compiles ? sample(psrc, flags, rng) : null;
      if (s === null) fallbacks++;
      else prefix = s;
    }
    add(prefix, unit!);
    add("", unit!);
  }
  add("", "a");
  add("", "\\\"");
  return { probes: [...probes.values()], fallbacks, atoms: allAtoms.length };
}

function probe(p: Probe, tail: string, size: number): string {
  // prefix sample + the unit repeated to fill `size` bytes + a failing tail
  return p.prefix + p.unit.repeat(Math.max(1, Math.floor(size / p.unit.length))) + tail;
}

function verdictOf(t32: number, t256: number): string {
  if (t256 >= SLOW_MS) return "slow";
  if (t256 < OK_MS) return "ok";
  return t256 / Math.max(t32, 0.01) <= LINEAR_TOLERANCE_RATIO ? "ok" : "superlinear";
}

type TimedProbe = { t32: number; t256: number };
type Res = { v: string; t32: number | null; t256: number | null; ratio: number | null; load1: number; fb: number;
             trunc: boolean | null };

function pickFinal(first: Res, second?: Res): Res {
  // synth-timeout and crash mean "no measurement". Under the plain rank rule a first-pass timeout whose re-run stalled in
  // synthesis would end as synth-timeout (lower rank) and lose the ReDoS evidence, so any measured verdict (ok, unprobed,
  // superlinear, slow, timeout) beats them whichever pass it came from. Better rank (then lower t256) decides only when
  // both are measured or neither is.
  if (!second) return first;
  const measured = (r: Res) => r.v !== "synth-timeout" && r.v !== "crash";
  if (measured(first) !== measured(second)) return measured(first) ? first : second;
  const rf = VERDICT_RANK[first.v];
  const rs = VERDICT_RANK[second.v];
  return rs < rf || (rs === rf && (second.t256 ?? Infinity) < (first.t256 ?? Infinity)) ? second : first;
}
function keyResult(probes: TimedProbe[]): Pick<Res, "v" | "t32" | "t256" | "ratio"> {
  // each probe is judged on its OWN (t32, t256) pair; the key takes the worst verdict, ties by the larger t256
  if (!probes.length) return { v: "unprobed", t32: null, t256: null, ratio: null };
  let worst = probes[0];
  let wv = verdictOf(worst.t32, worst.t256);
  for (const p of probes.slice(1)) {
    const v = verdictOf(p.t32, p.t256);
    if (VERDICT_RANK[v] > VERDICT_RANK[wv] || (v === wv && p.t256 > worst.t256)) { worst = p; wv = v; }
  }
  return { v: wv, t32: worst.t32, t256: worst.t256, ratio: worst.t256 / Math.max(worst.t32, 0.01) };
}

function selfCheck() {
  const eq = (got: unknown, want: unknown, what: string) => {
    if (got !== want) { console.error(`self-check FAILED: ${what}: got ${got}, want ${want}`); process.exit(1); }
  };
  const table: [number, number, string][] = [
    [0.01, 1.99, "ok"], [0.01, 2, "superlinear"], [0.3, 19, "superlinear"], [5, 40, "ok"], [0.5, 6, "ok"],
    [0.5, 6.1, "superlinear"], [9, 99.9, "ok"], [8, 100, "slow"], [0, 1.5, "ok"], [0, 3, "superlinear"], [50, 400, "slow"],
  ];
  for (const [a, b, want] of table) eq(verdictOf(a, b), want, `verdictOf(${a}, ${b})`);
  // the review pairing case: probe A 5 -> 40 (ratio 8) and probe B 0.3 -> 19 (ratio 63): per-key maxima (5, 40)
  // would pass, per-probe judgement must give superlinear
  const pair = keyResult([{ t32: 5, t256: 40 }, { t32: 0.3, t256: 19 }]);
  eq(pair.v, "superlinear", "pairing case verdict");
  eq(pair.t256, 19, "pairing case worst probe");
  eq(keyResult([]).v, "unprobed", "no probes");
  // synth-timeout must be retried (rank >= superlinear) and rank just below timeout
  eq(VERDICT_RANK["synth-timeout"] >= VERDICT_RANK.superlinear, true, "synth-timeout is retried");
  eq(VERDICT_RANK["synth-timeout"] === VERDICT_RANK.timeout - 1, true, "synth-timeout ranks just below timeout");
  const R = (v: string, t256: number | null): Res => ({ v, t32: null, t256, ratio: null, load1: 0, fb: 0, trunc: null });
  eq(pickFinal(R("timeout", 2000), R("synth-timeout", null)).v, "timeout", "first timeout + second synth-timeout");
  eq(pickFinal(R("synth-timeout", null), R("slow", 150)).v, "slow", "first synth-timeout + second slow");
  eq(pickFinal(R("ok", 0.5), undefined).v, "ok", "first ok, no second");
  eq(pickFinal(R("crash", null), R("ok", 0.5)).v, "ok", "first crash + second ok");
  eq(pickFinal(R("slow", 200), R("superlinear", 20)).v, "superlinear", "both measured: better rank wins");
  eq(pickFinal(R("synth-timeout", null), R("crash", null)).v, "synth-timeout", "neither measured: lower rank (synth-timeout) wins");
  // \xHH, \uHHHH, \cX are one atom each; the probe unit is the decoded character
  eq(atomsOf("\\x41+\\u0042*\\cA+").map((a) => a.text).join("|"), "\\x41|\\u0042|\\cA", "escape atoms");
  const escSrc = "\\x41+\\u0042*\\cA+";
  const esc = probesFor(new RegExp(escSrc), escSrc, makeRng(1));
  eq(["A", "B", "\x01"].every((u) => esc.probes.some((p) => p.unit === u)), true, "escape probe units");
  eq(esc.atoms, 3, "atom count");
  eq(keyResult([{ t32: 1, t256: 150 }, { t32: 0.3, t256: 19 }]).v, "slow", "slow beats superlinear");
  console.log("self-check ok");
}

function send(line: string) { fs.writeSync(1, line + "\n"); } // unbuffered: the parent must see S and P at once

async function child(batchPath: string) {
  const items: { i: number; src: string; flags: string }[] = JSON.parse(await Bun.file(batchPath).text());
  for (const it of items) {
    send("S " + it.i);
    const re = new RegExp(it.src, it.flags.replace(/[gy]/g, ""));
    const { probes, fallbacks, atoms } = probesFor(re, it.src, makeRng(it.i + 1));
    send("Q"); // synthesis finished: the parent now treats a timeout kill as the regex, before this line as randexp
    const cases = probes.flatMap((p) => TAILS.map((tail) => ({ p, tail })));
    // warm-up: one test on a 64-byte version of every probe, before any timing
    for (const c of cases) { send("P"); re.test(probe(c.p, c.tail, 64)); }
    const timed: TimedProbe[] = [];
    for (const c of cases) {
      const t = [0, 0];
      let matched = false;
      for (let si = 0; si < SIZES.length && !matched; si++) {
        const inp = probe(c.p, c.tail, SIZES[si]);
        let best = Infinity;
        for (let r = 0; r < RUNS; r++) {
          send("P");
          const t0 = performance.now();
          const m = re.test(inp);
          const dt = performance.now() - t0;
          if (m) { matched = true; break; } // only a probe that FAILS to match exercises the failing tail: discard it
          best = Math.min(best, dt);
          if (best > SLOW_MS) break; // run 1 already slow: runs 2 and 3 cannot change the verdict
        }
        t[si] = best;
      }
      if (!matched) timed.push({ t32: t[0], t256: t[1] });
    }
    send(`R ${it.i} ${loadavg()[0].toFixed(2)} ${fallbacks} ${atoms > MAX_ATOMS ? 1 : 0} ${JSON.stringify(timed)}`);
  }
}

async function runBatch(items: { i: number; src: string; flags: string }[], out: Map<number, Res>, dir: string) {
  let pending = items;
  while (pending.length) {
    const path = dir + "/jsc-batch.json";
    await Bun.write(path, JSON.stringify(pending));
    // child stderr (an exception message may quote the pattern) is appended to a log in the gitignored output directory
    const errFd = fs.openSync(dir + "/" + LOG_NAME, "a");
    let proc: ReturnType<typeof Bun.spawn>;
    let timedOut = false;
    let qSeen = false; // the current key finished probe synthesis (child sent Q)
    let current: number | null = null;
    // try/finally: the descriptor is closed even when spawn, a read or JSON.parse throws
    try {
      proc = Bun.spawn(["bun", import.meta.path, "--child", path], { stdout: "pipe", stderr: errFd });
      const reader = (proc.stdout as ReadableStream<Uint8Array>).getReader();
      const dec = new TextDecoder();
      let buf = "";
      let timer: ReturnType<typeof setTimeout> | null = null;
      const arm = () => {
        if (timer) clearTimeout(timer);
        timer = setTimeout(() => { timedOut = true; proc.kill(9); }, TIMEOUT_MS);
      };
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let nl;
        while ((nl = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, nl);
          buf = buf.slice(nl + 1);
          const [tag, idx, load, fb, trunc, json] = line.split(" ");
          if (tag === "S") { current = Number(idx); qSeen = false; arm(); }
          if (tag === "Q") { qSeen = true; arm(); }
          if (tag === "P") arm();
          if (tag === "R") {
            out.set(Number(idx), { ...keyResult(JSON.parse(json)), load1: Number(load), fb: Number(fb), trunc: trunc === "1" });
            current = null;
            if (timer) clearTimeout(timer);
          }
        }
      }
      if (timer) clearTimeout(timer);
      await proc.exited;
    } finally {
      fs.closeSync(errFd);
    }
    const doneSet = new Set(out.keys());
    if (current !== null && !doneSet.has(current)) {
      // A kill before Q means probe synthesis (randexp on an untrusted pattern) stalled, not the regex: it used to be
      // recorded as a ReDoS timeout, which put randexp stalls into the catalog as ReDoS. After Q the run is the regex.
      const v = !timedOut ? "crash" : qSeen ? "timeout" : "synth-timeout";
      out.set(current, { v, t32: null, t256: v === "timeout" ? TIMEOUT_MS : null, ratio: null, load1: loadavg()[0], fb: 0,
                         trunc: null });
    }
    pending = pending.filter((it) => !out.has(it.i));
    if (current === null && pending.length && !timedOut) {
      // child died between keys: do not loop forever
      for (const it of pending) out.set(it.i, { v: "crash", t32: null, t256: null, ratio: null, load1: loadavg()[0], fb: 0, trunc: null });
      pending = [];
    }
  }
}

function usage(msg: string): never {
  console.error(msg + "\nusage: bun jsc_compile.ts <dedup.jsonl> [--out <path>] | --self-check");
  process.exit(2);
}

async function waitForLoad(): Promise<{ waitedS: number; met: boolean }> {
  // a re-run under heavy load would measure the load, not the regex: wait for loadavg[0] < core count, at most 20 min
  const t0 = Date.now();
  while (loadavg()[0] >= cpus().length) {
    if (Date.now() - t0 >= LOAD_WAIT_MAX_MS) return { waitedS: Math.round((Date.now() - t0) / 1000), met: false };
    await Bun.sleep(LOAD_POLL_MS);
  }
  return { waitedS: Math.round((Date.now() - t0) / 1000), met: true };
}

async function main() {
  const args = process.argv.slice(2);
  if (args[0] === "--child") return child(args[1]);
  if (args[0] === "--self-check") return selfCheck();
  const outFlag = args.indexOf("--out");
  if (outFlag >= 0 && (outFlag + 1 >= args.length || args[outFlag + 1].startsWith("--"))) usage("--out needs a path");
  // outFlag is -1 without --out: exclude nothing then (j !== 0 would drop the input path)
  const positional = args.filter((_, j) => outFlag < 0 || (j !== outFlag && j !== outFlag + 1));
  if (positional.length !== 1) usage("expected exactly one input path");
  const dedupPath = path.resolve(positional[0]);
  const writePath = outFlag >= 0 ? path.resolve(args[outFlag + 1]) : dedupPath; // without --out the input is rewritten
  const dir = path.dirname(writePath);
  fs.mkdirSync(dir, { recursive: true });
  const t0 = Date.now();
  const load0 = loadavg()[0];
  // the script's own identity goes into _jsc.md: a report is only comparable with another from the same script text
  const scriptSha = createHash("sha256").update(fs.readFileSync(import.meta.path)).digest("hex").slice(0, 16);
  const randexpVersion = JSON.parse(fs.readFileSync(path.join(path.dirname(import.meta.path), "node_modules/randexp/package.json"), "utf8")).version;
  const stderrLines0 = lineCount(dir + "/" + LOG_NAME);
  const cores = cpus().length;
  const keys: Key[] = (await Bun.file(dedupPath).text()).split("\n").filter(Boolean).map((l) => JSON.parse(l));
  const tally: Record<string, number> = {};
  const bump = (k: string) => { tally[k] = (tally[k] || 0) + 1; };
  const todo: { i: number; src: string; flags: string }[] = [];
  keys.forEach((k, i) => {
    const t = translate(k.regex ?? "", k.flags_norm ?? "");
    k.jsc_translated = t.translated;
    for (const f of ["redos", "redos_ms", "redos_ms_32k", "redos_ratio", "redos_load1", "redos_load1_first", "redos_load_high",
                     "redos_first", "redos_rerun", "redos_atoms_truncated"]) k[f] = null;
    if (t.unsupported) {
      k.jsc_compiles = false;
      k.jsc_error_kind = t.unsupported;
    } else {
      try {
        new RegExp(t.src, t.flags);
        k.jsc_compiles = true;
        k.jsc_error_kind = null;
      } catch (e: any) {
        k.jsc_compiles = false;
        k.jsc_error_kind = errorKind(String(e?.message ?? e));
      }
    }
    bump("compile:" + (k.jsc_compiles ? "yes" : k.jsc_error_kind));
    if (k.jsc_translated) bump("translated");
    if (k.jsc_compiles && k.category === "secret" && PERMISSIVE.test(k.canonical_license ?? "")) {
      todo.push({ i, src: t.src, flags: t.flags });
    }
  });
  const first = new Map<number, Res>();
  const second = new Map<number, Res>();
  let retry: typeof todo = [];
  let loadRerun = load0;
  let gate = { waitedS: 0, met: true };
  try {
    for (let b = 0; b < todo.length; b += BATCH) await runBatch(todo.slice(b, b + BATCH), first, dir);
    // re-run pass: every key that is slower than ok (unprobed excepted: nothing to re-measure) gets one more run in a
    // fresh child, once the machine is quiet; the better verdict stands
    retry = todo.filter((it) => VERDICT_RANK[first.get(it.i)!.v] >= VERDICT_RANK.superlinear);
    if (retry.length) gate = await waitForLoad();
    loadRerun = loadavg()[0];
    for (let b = 0; b < retry.length; b += BATCH) await runBatch(retry.slice(b, b + BATCH), second, dir);
  } finally {
    // the batch file holds pattern text: always remove it, never leave it beside the reports
    fs.rmSync(dir + "/jsc-batch.json", { force: true });
  }
  const firstTally: Record<string, number> = {};
  let fbKeys = 0;
  let truncKeys = 0;
  let truncUnknown = 0;
  let fbTotal = 0;
  let highLoad = 0;
  for (const [i, f] of first) {
    const s = second.get(i);
    const fin = pickFinal(f, s);
    const k = keys[i];
    const r2 = (x: number | null) => (x === null ? null : Math.round(x * 100) / 100);
    k.redos = fin.v;
    k.redos_ms = r2(fin.t256);
    k.redos_ms_32k = r2(fin.t32);
    k.redos_ratio = r2(fin.ratio);
    k.redos_load1 = fin.load1;
    k.redos_load1_first = f.load1;
    k.redos_load_high = fin.load1 > cores;
    k.redos_first = f.v;
    k.redos_rerun = s !== undefined;
    if (k.redos_load_high) highLoad++;
    bump("redos:" + fin.v);
    firstTally[f.v] = (firstTally[f.v] || 0) + 1;
    if (f.fb) { fbKeys++; fbTotal += f.fb; }
    // the flag comes from the child's R line; a key killed before it reported has none (null), the second pass may supply it
    const tr = f.trunc ?? s?.trunc ?? null;
    k.redos_atoms_truncated = tr;
    if (tr === true) truncKeys++;
    if (tr === null) truncUnknown++;
  }
  await Bun.write(writePath, keys.map((k) => JSON.stringify(k)).join("\n") + "\n");
  const load2 = loadavg()[0];
  const fmt = (r: Record<string, number>) => Object.keys(r).sort().map((k) => `${k}=${r[k]}`).join(" ") || "none";
  const finalTally: Record<string, number> = {};
  for (const k of Object.keys(tally)) if (k.startsWith("redos:")) finalTally[k.slice(6)] = tally[k];
  const stderrLines = lineCount(dir + "/" + LOG_NAME);
  const lines = ["# JavaScriptCore compile and ReDoS check (TRDD-Q6LPJTPO acceptance)", "",
    `Bun ${Bun.version}. Keys ${keys.length}; timed ${todo.length} (compiles, category secret, permissive license).`, "",
    `- sizes: ${SIZES.join(", ")} bytes; tails: ${TAILS.map((t) => JSON.stringify(t)).join(", ")}; ` +
    `${RUNS} runs per probe (minimum), runs 2 and 3 skipped when run 1 exceeds ${SLOW_MS} ms; 64-byte warm-up per probe`,
    `- probes: up to ${MAX_ATOMS} quantified atoms per key, each with a prefix sample and without, plus the generic units; ` +
    `a probe that matches at either size is discarded; a key with no probe left is unprobed`,
    `- verdict per probe: slow at 256 KB >= ${SLOW_MS} ms; ok below ${OK_MS} ms; otherwise ok if t256/max(t32,0.01) <= ` +
    `${LINEAR_TOLERANCE_RATIO} else superlinear; the key takes the worst probe`,
    `- linear tolerance ratio: ${LINEAR_TOLERANCE_RATIO}; hard timeout per timed run: ${TIMEOUT_MS} ms`,
    `- os.loadavg()[0]: start ${load0.toFixed(2)}, before re-run ${loadRerun.toFixed(2)}, end ${load2.toFixed(2)}; cores ${cores}`,
    `- load gate before the re-run: waited ${gate.waitedS} s, met ${gate.met}; keys whose final load1 exceeded the core count: ${highLoad}`,
    `- re-run pass: ${retry.length} keys re-run once in a fresh child`,
    `- prefix synthesis is heuristic; randexp fallbacks (empty prefix or skipped group unit): ${fbTotal} in ${fbKeys} keys (first pass, keys that timed out are not counted)`,
    `- unprobed keys (no failing probe): ${finalTally.unprobed ?? 0}`,
    `- keys truncated by the MAX_ATOMS cap: ${truncKeys} of ${todo.length} (flag unknown for ${truncUnknown} keys killed before they reported)`,
    `- child stderr log: ${LOG_NAME} in the output directory, ${stderrLines} lines (${stderrLines - stderrLines0} added by this run)`,
    `- script sha256 (first 16 hex): ${scriptSha}; randexp ${randexpVersion}`,
    `- synth-timeout: killed while probe synthesis (randexp) ran, before any regex was timed; timeout: a timed regex run overran ${TIMEOUT_MS} ms`,
    `- verdicts, first pass: ${fmt(firstTally)}`, `- verdicts, final: ${fmt(finalTally)}`,
    `- wall time: ${((Date.now() - t0) / 1000).toFixed(1)} s`, ""];
  for (const k of Object.keys(tally).sort()) lines.push(`- ${k}: ${tally[k]}`);
  await Bun.write(path.join(dir, "_jsc.md"), lines.join("\n") + "\n");
  console.log(Object.keys(tally).sort().map((k) => `${k}=${tally[k]}`).join(" "), "timed=" + todo.length,
    "first:", fmt(firstTally), "fallbacks:", fbTotal, "fb_keys:", fbKeys, "gate:", gate.waitedS + "s/" + gate.met,
    "load:", load0.toFixed(2), loadRerun.toFixed(2), load2.toFixed(2));
}

await main();
