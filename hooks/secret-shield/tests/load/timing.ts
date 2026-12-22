// Super-linear-time check for a text-scanning function (quadratic or worse is the scope; a mild slowdown is not). The verdict rests on a RATIO of two
// timings of the same machine, never an absolute duration, so machine speed cancels out: growing the text by `step` costs about `step` times as long when
// the scan is linear and about step * step as long when it is quadratic (8 and 64 at the 8x step).
// Load makes single timings jump, but noise only ever ADDS time to a run, so the minimum of many runs of one size converges down to its true cost. The two
// sizes are sampled interleaved, in alternating order inside each pair (the run after a big one pays its garbage-collection debt, so a fixed order would
// bias one size), and the minimum of each is kept across rounds. A wrong "linear" verdict for a quadratic scan is UNLIKELY, not impossible: it needs the big
// minimum to reach its true cost while the small minimum stays inflated, so two protections apply: the verdict is "linear" only when the ratio is under
// the limit in two consecutive rounds, or when the small minimum did not move in the round that brought the ratio under the limit.
// "escaped" is a distinct verdict, never a pass: a big run under ESCAPE_MS is too fast to time. The sizes are grown by `step` while the big run is under
// ESCAPE_MS, up to SIZE_CAP; a row still under ESCAPE_MS there proves nothing and the caller must assert it false.
export const RUNS_PER_ROUND = 5
// Whether the runtime can count CPU time (see "WHY the clock is process CPU time" below).
const hasCpuClock = typeof process !== "undefined" && typeof process.cpuUsage === "function"
export const CLOCK: "cpu" | "wall" = hasCpuClock ? "cpu" : "wall"
// The round cap. A quadratic scan always uses all of them, so the test that calls this needs an explicit timeoutMs (Bun's default is 5000 ms).
// WHY fewer rounds on the wall clock (TRDD-Z41A13XV, 2026-12-22): on a busy host more rounds do not settle a wall-clock ratio. The card growth test used all 10,
// took 67 to 154 s and still failed, and the whole suite then ran past its 300 s limit. scripts/run_secret_shield_tests.py decides such a test on CPU time under bun.
// Fewer rounds are never looser: "linear" needs the same proof, so a scan can only lose a pass here, not gain one.
export const ROUNDS = hasCpuClock ? 10 : 4
export const ESCAPE_MS = 2
export const SIZE_CAP = 16 * 1024 * 1024
// The growth precheck samples the big text up to this many times and grows the sizes as soon as ONE run is under ESCAPE_MS: noise only adds time, so a single fast run
// proves the true cost is that low. Growth stops only when all of them are at or above ESCAPE_MS (a minimum of 3 was fooled under load by a 0.4 ms scan).
export const GROWTH_SAMPLES = 10
// The limit is step * LIMIT_FACTOR. The geometric midpoint of linear (step) and quadratic (step * step) is step * sqrt(step), 2.83 at 8x; linear code
// reached a ratio of 10.5 (1.3 * step) at a load average of 125, and the 1.5 of TRDD-Q6LPJTPO's single-shot rule (12 at 8x) is too tight for that.
export const LIMIT_FACTOR = 2.6

export type Verdict = 'linear' | 'superlinear' | 'escaped' | 'out-of-rounds'
export type Round = { small: number; big: number }
export type Timing = { verdict: Verdict; small: number; big: number; ratio: number; rounds: number; smallSize: number; bigSize: number; trajectory: Round[]; sink: number }

// The outcome when no round decided. WHY distinct (TRDD-OD5Z90YL, design/specs/redos-load-harness-d8.md): this used to be a bare 'superlinear' for every undecided trajectory, so a run whose
// ratio had dropped under the limit only in the last round, with too few rounds left to confirm it, was reported as a superlinear detection. A mutant row must not count that as a detection,
// and a linear row must not read it as a plain superlinear failure. 'superlinear' stays the verdict when the last ratio is at or over the limit (the ratio never settled under it), and
// 'out-of-rounds' is returned when the last ratio is under the limit but unconfirmed.
export const exhausted = (trajectory: Round[], step: number, factor: number): Verdict => {
  const last = trajectory[trajectory.length - 1]
  return last.big / last.small >= step * factor ? 'superlinear' : 'out-of-rounds'
}

// The decision made after the last round of `trajectory`, or undefined when more rounds are needed. Minima in the trajectory are cumulative.
export const judge = (trajectory: Round[], step: number, factor: number): Verdict | undefined => {
  const last = trajectory[trajectory.length - 1]
  if (last.big < ESCAPE_MS) return 'escaped'
  const limit = step * factor
  if (last.big / last.small >= limit || trajectory.length < 2) return undefined
  const before = trajectory[trajectory.length - 2]
  return before.big / before.small < limit || before.small === last.small ? 'linear' : undefined
}

// Replays a whole trajectory under another factor, for comparing limits on the same samples.
export const replay = (trajectory: Round[], step: number, factor: number): { verdict: Verdict; round: number } => {
  for (let n = 1; n <= trajectory.length; n++) {
    const verdict = judge(trajectory.slice(0, n), step, factor)
    if (verdict !== undefined) return { verdict, round: n }
  }
  return { verdict: exhausted(trajectory, step, factor), round: trajectory.length }
}

// WHY the clock is process CPU time when the runtime has it (release-gate flake 2026-11-29: two linear scans judged superlinear, ratios 29.9 and 30.4 against a limit of 20.8, at a 1-minute load average of 184 on 14 cores): wall time keeps running while the process is preempted, and under
// 13x oversubscription a long run is preempted far more often than a short one, so the big minimum never converged down to its true cost. CPU time (user + system) is not spent while the process is preempted, so host load stops inflating the
// big run, and a quadratic scan still costs quadratic CPU, so the detection power is unchanged. Without process.cpuUsage the wall clock stays.
const cpuMicros = (): number => {
  const usage = process.cpuUsage()
  return usage.user + usage.system
}
const stamp = (): number => (hasCpuClock ? cpuMicros() : performance.now())
const elapsed = (started: number): number => (hasCpuClock ? (cpuMicros() - started) / 1000 : performance.now() - started)

// `run` returns a number (a length, a count) so the work cannot be discarded as unused; the sum of the results is returned as `sink`.
export const measureLinear = (
  run: (text: string) => number,
  make: (size: number) => string,
  smallSize: number,
  bigSize: number,
  options: { stopEarly?: boolean; factor?: number } = {},
): Timing => {
  const step = bigSize / smallSize
  const factor = options.factor ?? LIMIT_FACTOR
  let sink = 0
  const once = (text: string): number => {
    const started = stamp()
    sink = (sink + run(text)) % 1e15
    return elapsed(started)
  }
  let smallText = make(smallSize)
  let bigText = make(bigSize)
  const grows = (): boolean => {
    for (let i = 0; i < GROWTH_SAMPLES; i++) if (once(bigText) < ESCAPE_MS) return true
    return false
  }
  once(smallText)
  once(bigText)
  while (grows() && bigSize * step <= SIZE_CAP) {
    smallSize = bigSize
    bigSize *= step
    smallText = bigText
    bigText = make(bigSize)
    once(smallText)
    once(bigText)
  }
  let trajectory: Round[] = []
  let small = Infinity
  let big = Infinity
  let verdict: Verdict | undefined
  for (let round = 1; round <= ROUNDS; round++) {
    for (let i = 0; i < RUNS_PER_ROUND; i++) {
      if ((i + round) % 2 === 0) {
        small = Math.min(small, once(smallText))
        big = Math.min(big, once(bigText))
      } else {
        big = Math.min(big, once(bigText))
        small = Math.min(small, once(smallText))
      }
    }
    trajectory.push({ small, big })
    // WHY grow here too (release-gate flake 2026-11-28, ratio 7.57 after 1 round at 32-256 KB): the growth precheck can be fooled the
    // other way, when load inflates every one of its samples so the sizes stay small and the calmer rounds then time the big text under
    // ESCAPE_MS. That is a size too small to time, not an escape, so grow and start the rounds over; 'escaped' then means only that the
    // scan is still too fast at SIZE_CAP. Bounded: every restart multiplies bigSize by step.
    if (big < ESCAPE_MS && bigSize * step <= SIZE_CAP) {
      smallSize = bigSize
      bigSize *= step
      smallText = bigText
      bigText = make(bigSize)
      once(smallText)
      once(bigText)
      trajectory = []
      small = Infinity
      big = Infinity
      verdict = undefined
      round = 0
      continue
    }
    const decided = judge(trajectory, step, factor)
    if (decided !== undefined && verdict === undefined) verdict = decided
    if (verdict !== undefined && options.stopEarly !== false) break
  }
  return { verdict: verdict ?? exhausted(trajectory, step, factor), small, big, ratio: big / small, rounds: trajectory.length, smallSize, bigSize, trajectory, sink }
}

// The minimum duration of `n` timed calls of `run`, after one untimed warm-up call, for an ABSOLUTE bound ("under 100 ms"). WHY the minimum: noise (host load, a garbage collection, a cold JIT) only ever ADDS time to a run, so the minimum of n runs converges down to the true cost; a single-shot timing flaked the release gate under load (TRDD-5J3ITQXY). `run` returns a number (a length, a count) so the work cannot be discarded as unused; the sum of the results is returned as `sink`.
export const minMs = (run: () => number, n: number): { ms: number; sink: number } => {
  let sink = run() % 1e15
  let ms = Infinity
  for (let i = 0; i < n; i++) {
    const started = stamp()
    sink = (sink + run()) % 1e15
    ms = Math.min(ms, elapsed(started))
  }
  return { ms, sink }
}
