// Direct measurement of what the secret-shield hides. Every fake value is built at run time from a seeded PRNG;
// no secret-shaped literal exists in this source (prefixes are joined with P). Prints counts only, never a value.
import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { redact, redactBlocks, redactDeep } from '../../hooks/secret-shield/patterns'

const ROOT = join(import.meta.dir, '..', '..')
const OUT = process.argv[2]
if (!OUT) throw new Error('usage: bun direct_tests.ts <out-dir>')
const CATALOG = join(ROOT, 'reports_dev/secret-shield/corpus-mining/_catalog-dedup.jsonl')
const SEED = 20261104

const P = (...a: string[]): string => a.join('')

function mulberry32(a: number): () => number {
  return () => {
    a |= 0
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
const rng = mulberry32(SEED)
const ALNUM = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
const HEX = '0123456789abcdef'
const B64URL = ALNUM + '-_'
const B64 = ALNUM + '+/'
const UPPERDIG = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
const DIGITS = '0123456789'
const rs = (alpha: string, n: number): string => {
  let s = ''
  for (let i = 0; i < n; i++) s += alpha[Math.floor(rng() * alpha.length)]
  return s
}

type Part = string | { r: string }
type Fake = { value: string; segs: string[] }
const mk = (...parts: Part[]): Fake => ({
  value: parts.map(p => (typeof p === 'string' ? p : p.r)).join(''),
  segs: parts.filter((p): p is { r: string } => typeof p !== 'string').map(p => p.r),
})
const g = {
  alnum: (n: number) => ({ r: rs(ALNUM, n) }),
  hex: (n: number) => ({ r: rs(HEX, n) }),
  b64url: (n: number) => ({ r: rs(B64URL, n) }),
  b64: (n: number) => ({ r: rs(B64, n) }),
  digits: (n: number) => ({ r: rs(DIGITS, n) }),
  upperdig: (n: number) => ({ r: rs(UPPERDIG, n) }),
  upper: (n: number) => ({ r: rs(ALNUM.slice(0, 26), n) }),
}
type Gen = typeof g

type Form = { form: string; line: (v: string) => string }
type Case = { family: string; variant: string; build: (g: Gen) => Fake; name: string; jname?: string; forms?: Form[]; extra?: Form[] }

const defaultForms = (name: string, jname: string): Form[] => [
  { form: 'bare', line: v => `Found in the log: ${v} (end)` },
  { form: 'env', line: v => `${name}=${v}` },
  { form: 'env-quoted', line: v => `${name}="${v}"` },
  { form: 'json', line: v => `{"${jname}": "${v}"}` },
]

const pemBody = (): string[] => Array.from({ length: 26 }, () => rs(B64, 64))
const saJson = (v: string): string =>
  `{"type": "service_account", "project_id": "demo-proj", "private_key": "${v}", "client_email": "[REDACTED EMAIL]"}`

const CASES: Case[] = []
const add = (c: Case): void => void CASES.push(c)

// GitHub
for (const k of ['p', 'o', 'u', 's', 'r']) add({ family: 'GitHub', variant: P('gh', k, '_+36'), build: g => mk(P('gh', k, '_'), g.alnum(36)), name: 'GITHUB_TOKEN' })
add({ family: 'GitHub', variant: 'fine-grained +82', build: g => mk(P('github', '_pat_'), g.alnum(22), '_', g.alnum(59)), name: 'GITHUB_TOKEN' })
add({ family: 'GitHub', variant: 'legacy 40-hex', build: g => mk(g.hex(40)), name: 'GITHUB_TOKEN' })
// Slack
add({ family: 'Slack', variant: 'xoxb', build: g => mk(P('xo', 'xb-'), g.digits(12), '-', g.digits(13), '-', g.alnum(24)), name: 'SLACK_BOT_TOKEN' })
add({ family: 'Slack', variant: 'xoxp', build: g => mk(P('xo', 'xp-'), g.digits(12), '-', g.digits(12), '-', g.digits(13), '-', g.hex(32)), name: 'SLACK_TOKEN' })
add({ family: 'Slack', variant: 'xoxa', build: g => mk(P('xo', 'xa-2-'), g.digits(12), '-', g.digits(13), '-', g.alnum(32)), name: 'SLACK_TOKEN' })
add({ family: 'Slack', variant: 'xapp', build: g => mk(P('xa', 'pp-1-A'), g.upper(10), '-', g.digits(13), '-', g.hex(64)), name: 'SLACK_APP_TOKEN' })
add({ family: 'Slack', variant: 'xoxe', build: g => mk(P('xo', 'xe-1-'), g.alnum(146)), name: 'SLACK_TOKEN' })
add({ family: 'Slack', variant: 'xoxe.xoxp', build: g => mk(P('xo', 'xe.xoxp-1-'), g.alnum(160)), name: 'SLACK_TOKEN' })
add({ family: 'Slack', variant: 'webhook URL', build: g => mk(P('https://hooks.', 'slack.com/services/T'), g.upper(9), '/B', g.upper(9), '/', g.alnum(24)), name: 'SLACK_WEBHOOK_URL' })
// Stripe
add({ family: 'Stripe', variant: 'sk_live +24', build: g => mk(P('sk_', 'live_'), g.alnum(24)), name: 'STRIPE_SECRET_KEY' })
add({ family: 'Stripe', variant: 'sk_live +99', build: g => mk(P('sk_', 'live_'), g.alnum(99)), name: 'STRIPE_SECRET_KEY' })
add({ family: 'Stripe', variant: 'rk_live +24', build: g => mk(P('rk_', 'live_'), g.alnum(24)), name: 'STRIPE_RESTRICTED_KEY' })
add({ family: 'Stripe', variant: 'sk_test +24', build: g => mk(P('sk_', 'test_'), g.alnum(24)), name: 'STRIPE_SECRET_KEY' })
add({ family: 'Stripe', variant: 'whsec +32', build: g => mk(P('wh', 'sec_'), g.alnum(32)), name: 'STRIPE_WEBHOOK_SECRET' })
// OpenAI
add({ family: 'OpenAI', variant: 'sk- +48', build: g => mk(P('s', 'k-'), g.alnum(48)), name: 'OPENAI_API_KEY' })
add({ family: 'OpenAI', variant: 'sk- 20+T3BlbkFJ+20', build: g => mk(P('s', 'k-'), g.alnum(20), 'T3BlbkFJ', g.alnum(20)), name: 'OPENAI_API_KEY' })
add({ family: 'OpenAI', variant: 'sk-proj-', build: g => mk(P('s', 'k-proj-'), g.b64url(74), 'T3BlbkFJ', g.b64url(74)), name: 'OPENAI_API_KEY' })
add({ family: 'OpenAI', variant: 'sk-svcacct-', build: g => mk(P('s', 'k-svcacct-'), g.b64url(58), 'T3BlbkFJ', g.b64url(58)), name: 'OPENAI_API_KEY' })
// Anthropic
add({ family: 'Anthropic', variant: 'sk-ant-api03-', build: g => mk(P('s', 'k-ant-api03-'), g.b64url(93), 'AA'), name: 'ANTHROPIC_API_KEY' })
add({ family: 'Anthropic', variant: 'sk-ant-admin01-', build: g => mk(P('s', 'k-ant-admin01-'), g.b64url(93), 'AA'), name: 'ANTHROPIC_ADMIN_KEY' })
// AWS
add({ family: 'AWS', variant: 'AKIA +16', build: g => mk(P('AK', 'IA'), g.upperdig(16)), name: 'AWS_ACCESS_KEY_ID' })
add({ family: 'AWS', variant: 'ASIA +16', build: g => mk(P('AS', 'IA'), g.upperdig(16)), name: 'AWS_ACCESS_KEY_ID' })
add({
  family: 'AWS',
  variant: 'secret 40-char',
  build: g => mk(g.b64(40)),
  name: 'AWS_SECRET_ACCESS_KEY',
  extra: [
    { form: 'ini', line: v => `aws_secret_access_key = ${v}` },
    { form: 'json-SecretAccessKey', line: v => `{"SecretAccessKey": "${v}"}` },
  ],
})
add({ family: 'AWS', variant: 'session token', build: g => mk('IQoJb3JpZ2luX2Vj', g.b64(356)), name: 'AWS_SESSION_TOKEN', extra: [{ form: 'ini', line: v => `aws_session_token = ${v}` }] })
// Google
add({ family: 'Google', variant: 'AIza +35', build: g => mk(P('AI', 'za'), g.b64url(35)), name: 'GOOGLE_API_KEY' })
add({ family: 'Google', variant: 'GOCSPX +28', build: g => mk(P('GOC', 'SPX-'), g.b64url(28)), name: 'GOOGLE_CLIENT_SECRET' })
add({ family: 'Google', variant: 'ya29 access token', build: g => mk(P('ya', '29.'), g.b64url(120)), name: 'GOOGLE_ACCESS_TOKEN' })
add({ family: 'Google', variant: '1// refresh token', build: g => mk('1//', g.b64url(43)), name: 'GOOGLE_REFRESH_TOKEN' })
add({
  family: 'Google',
  variant: 'service-account JSON private_key',
  build: () => {
    const lines = pemBody()
    return { value: P('-----BEGIN PRIVATE', ' KEY-----\\n') + lines.join('\\n') + P('\\n-----END PRIVATE', ' KEY-----\\n'), segs: lines }
  },
  name: 'GOOGLE_PRIVATE_KEY',
  forms: [{ form: 'sa-json-line', line: saJson }],
})
add({
  family: 'Google',
  variant: 'PEM block (raw multi-line)',
  build: () => {
    const lines = pemBody()
    return { value: P('-----BEGIN PRIVATE', ' KEY-----\n') + lines.join('\n') + P('\n-----END PRIVATE', ' KEY-----'), segs: lines }
  },
  name: 'GOOGLE_PRIVATE_KEY',
  forms: [{ form: 'pem-block', line: v => `the key follows:\n${v}\nend of key` }],
})
// npm, PyPI, Hugging Face, SendGrid, JWT
add({ family: 'npm', variant: 'npm_ +36', build: g => mk(P('np', 'm_'), g.alnum(36)), name: 'NPM_TOKEN', extra: [{ form: 'npmrc', line: v => `//registry.npmjs.org/:_authToken=${v}` }] })
add({ family: 'PyPI', variant: 'pypi-AgEIcHlwaS5vcmc', build: g => mk(P('py', 'pi-AgEIcHlwaS5vcmc'), g.b64url(150)), name: 'PYPI_TOKEN', extra: [{ form: 'pypirc', line: v => `password = ${v}` }] })
add({ family: 'Hugging Face', variant: 'hf_ +34', build: g => mk(P('h', 'f_'), g.alnum(34)), name: 'HF_TOKEN' })
add({ family: 'SendGrid', variant: 'SG.22.43', build: g => mk(P('S', 'G.'), g.b64url(22), '.', g.b64url(43)), name: 'SENDGRID_API_KEY' })
const bearerForm: Form = { form: 'bearer-header', line: v => `Authorization: Bearer ${v}` }
add({ family: 'JWT', variant: 'HS256', build: g => mk('eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.', 'eyJ', g.b64url(40), '.', g.b64url(43)), name: 'JWT_TOKEN', extra: [bearerForm] })
add({ family: 'JWT', variant: 'RS256', build: g => mk('eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.', 'eyJ', g.b64url(60), '.', g.b64url(342)), name: 'JWT_TOKEN', extra: [bearerForm] })

// Providers without a shield rule, formats from public knowledge.
const PROVIDER_CASES: Record<string, Case[]> = {
  gitlab: [{ family: 'gitlab', variant: 'glpat- +20', build: g => mk(P('gl', 'pat-'), g.b64url(20)), name: 'GITLAB_TOKEN' }],
  azure: [
    {
      family: 'azure',
      variant: 'storage AccountKey 88',
      build: g => {
        const body = g.b64(86)
        return { value: body.r + '==', segs: [body.r] }
      },
      name: 'AZURE_STORAGE_KEY',
      extra: [{ form: 'conn-string', line: v => `DefaultEndpointsProtocol=https;AccountName=demo;AccountKey=${v};EndpointSuffix=core.windows.net` }],
    },
    { family: 'azure', variant: 'AAD client secret (8Q~)', build: g => mk(g.alnum(3), '8Q~', { r: rs(B64URL + '.~', 34) }), name: 'AZURE_CLIENT_SECRET' },
  ],
  twilio: [
    { family: 'twilio', variant: 'auth token 32-hex', build: g => mk(g.hex(32)), name: 'TWILIO_AUTH_TOKEN' },
    { family: 'twilio', variant: 'API key SK+32hex', build: g => mk('SK', g.hex(32)), name: 'TWILIO_API_KEY' },
  ],
  discord: [
    { family: 'discord', variant: 'bot token', build: g => mk('M', g.b64url(23), '.', g.b64url(6), '.', g.b64url(27)), name: 'DISCORD_BOT_TOKEN' },
    { family: 'discord', variant: 'webhook URL', build: g => mk(P('https://discord', '.com/api/webhooks/'), g.digits(18), '/', g.b64url(68)), name: 'DISCORD_WEBHOOK_URL' },
  ],
  twitter: [
    { family: 'twitter', variant: 'bearer token', build: g => mk('AAAAAAAAAAAAAAAAAAAAA', g.alnum(40), '%2B', g.alnum(40)), name: 'TWITTER_BEARER_TOKEN' },
    { family: 'twitter', variant: 'consumer secret 50', build: g => mk(g.alnum(50)), name: 'TWITTER_CONSUMER_SECRET' },
    { family: 'twitter', variant: 'access token id-40', build: g => mk(g.digits(18), '-', g.alnum(40)), name: 'TWITTER_ACCESS_TOKEN' },
  ],
  shopify: [
    { family: 'shopify', variant: 'shpat_ +32hex', build: g => mk(P('sh', 'pat_'), g.hex(32)), name: 'SHOPIFY_ACCESS_TOKEN' },
    { family: 'shopify', variant: 'shpss_ +32hex', build: g => mk(P('sh', 'pss_'), g.hex(32)), name: 'SHOPIFY_SHARED_SECRET' },
  ],
  digitalocean: [
    { family: 'digitalocean', variant: 'dop_v1_ +64hex', build: g => mk(P('do', 'p_v1_'), g.hex(64)), name: 'DIGITALOCEAN_TOKEN' },
    { family: 'digitalocean', variant: 'doo_v1_ +64hex', build: g => mk(P('do', 'o_v1_'), g.hex(64)), name: 'DIGITALOCEAN_ACCESS_TOKEN' },
  ],
  mailgun: [
    { family: 'mailgun', variant: 'key- +32hex', build: g => mk('key-', g.hex(32)), name: 'MAILGUN_API_KEY' },
    { family: 'mailgun', variant: 'sending key 32-8-8 hex', build: g => mk(g.hex(32), '-', g.hex(8), '-', g.hex(8)), name: 'MAILGUN_API_KEY' },
  ],
  supabase: [{ family: 'supabase', variant: 'sbp_ +40hex', build: g => mk(P('sb', 'p_'), g.hex(40)), name: 'SUPABASE_ACCESS_TOKEN' }],
  telegram: [
    {
      family: 'telegram',
      variant: 'bot token',
      build: g => mk(g.digits(10), ':', g.b64url(35)),
      name: 'TELEGRAM_BOT_TOKEN',
      extra: [{ form: 'api-url', line: v => `https://api.telegram.org/bot${v}/getMe` }],
    },
  ],
  square: [
    { family: 'square', variant: 'sq0atp- +22', build: g => mk(P('sq', '0atp-'), g.b64url(22)), name: 'SQUARE_ACCESS_TOKEN' },
    { family: 'square', variant: 'sq0csp- +43', build: g => mk(P('sq', '0csp-'), g.b64url(43)), name: 'SQUARE_APPLICATION_SECRET' },
    { family: 'square', variant: 'EAAA +60', build: g => mk('EAAA', g.alnum(60)), name: 'SQUARE_ACCESS_TOKEN' },
  ],
  heroku: [
    {
      family: 'heroku',
      variant: 'API key UUID',
      build: g => {
        const a = [g.hex(8), g.hex(4), g.hex(4), g.hex(4), g.hex(12)]
        return { value: a.map(x => x.r).join('-'), segs: a.map(x => x.r) }
      },
      name: 'HEROKU_API_KEY',
    },
  ],
}

// Provider words that already have a shield rule, and catalog label words that name no provider.
const HAS_RULE = new Set(['aws', 'github', 'slack', 'stripe', 'openai', 'google', 'anthropic', 'sendgrid', 'pypi', 'jwt', 'hugging', 'npm', 'bearer', 'private'])
const NOT_PROVIDER = new Set(['generic', 'vss', 'gitleaks', 'secret', 'json', 'pem', 'database', 'credential', 'credentials', 'header', 'gls', 'hardcoded', 'password', 'url', 'http', 'new', 'sensitive', 'basic', 'api', 'access', 'auth', 'token', 'key', 'hard', 'gcp'])
const counts = new Map<string, number>()
for (const raw of readFileSync(CATALOG, 'utf8').split('\n')) {
  if (!raw) continue
  const o = JSON.parse(raw) as { category?: string; labels?: string[] }
  if (o.category !== 'secret' || !o.labels?.length) continue
  const w = String(o.labels[0]).toLowerCase().replace(/[^a-z0-9 ]/g, ' ').trim().split(/\s+/)[0]
  if (!w || HAS_RULE.has(w) || NOT_PROVIDER.has(w)) continue
  counts.set(w, (counts.get(w) ?? 0) + 1)
}
const top12 = [...counts].sort((a, b) => b[1] - a[1]).slice(0, 12)
const unknownFormat: string[] = []
for (const [name] of top12) {
  const cs = PROVIDER_CASES[name]
  if (cs) CASES.push(...cs)
  else unknownFormat.push(name)
}

// Generic naming forms with a 32-char mixed value.
type Naming = { variant: string; sep: string; quotes: boolean }
const NAMINGS: Naming[] = [
  ...['apikey', 'accesstoken', 'clientsecret', 'authtoken', 'secretkey', 'privatekey', 'password', 'API_KEY', 'apiKey'].map(n => ({ variant: `${n}=`, sep: `${n}=`, quotes: true })),
  ...['accessToken: ', 'api-key: ', 'client-secret: '].map(n => ({ variant: n.trim(), sep: n, quotes: true })),
  { variant: 'YAML apiKey:', sep: 'apiKey: ', quotes: true },
  { variant: 'export X_TOKEN=', sep: 'export X_TOKEN=', quotes: true },
]
for (const n of NAMINGS) {
  add({ family: 'naming-forms', variant: n.variant, build: g => mk(g.alnum(32)), name: 'X', forms: [
    { form: 'unquoted', line: v => `${n.sep}${v}` },
    { form: 'double-quoted', line: v => `${n.sep}"${v}"` },
  ] })
}
for (const key of ['apiKey', 'client_secret']) {
  add({ family: 'naming-forms', variant: `JSON {"${key}"}`, build: g => mk(g.alnum(32)), name: 'X', forms: [{ form: 'json', line: v => `{"${key}": "${v}"}` }] })
}

// ---- run ----
type PathName = 'redact' | 'redactDeep' | 'redactBlocks'
const PATHS: PathName[] = ['redact', 'redactDeep', 'redactBlocks']
const runPath = (p: PathName, line: string): string => {
  if (p === 'redact') return redact(line).text
  if (p === 'redactDeep') return (redactDeep({ v: line }).value as { v: string }).v
  return String(redactBlocks([{ type: 'text', text: line }]).content[0].text)
}
const survives = (out: string, f: Fake): boolean => {
  if (out.includes(f.value)) return true
  for (const seg of f.segs) for (let i = 0; i + 8 <= seg.length; i++) if (out.includes(seg.slice(i, i + 8))) return true
  return false
}
const kindsOf = (out: string): string[] => [...new Set([...out.matchAll(/\[JANITOR-REDACTED:([A-Za-z0-9_-]+)\]/g)].map(m => m[1]))].sort()

type Row = { family: string; variant: string; form: string; path: PathName; covered: boolean; kinds: string[] }
const rows: Row[] = []
for (const c of CASES) {
  const forms = c.forms ?? [...defaultForms(c.name, c.jname ?? c.name.toLowerCase()), ...(c.extra ?? [])]
  if (c.forms && c.extra) forms.push(...c.extra)
  for (const f of forms) {
    const fake = c.build(g)
    const line = f.line(fake.value)
    for (const p of PATHS) {
      const out = runPath(p, line)
      rows.push({ family: c.family, variant: c.variant, form: f.form, path: p, covered: !survives(out, fake), kinds: kindsOf(out) })
    }
  }
}

mkdirSync(OUT, { recursive: true })
writeFileSync(join(OUT, 'results.jsonl'), rows.map(r => JSON.stringify(r)).join('\n') + '\n')

// ---- markdown ----
const sha = createHash('sha256').update(readFileSync(import.meta.path)).digest('hex').slice(0, 16)
const blob = new TextDecoder().decode(Bun.spawnSync(['git', '-C', ROOT, 'hash-object', 'hooks/secret-shield/patterns.ts']).stdout).trim()
const families = [...new Set(rows.map(r => r.family))]
const cell = (b: boolean): string => (b ? 'yes' : 'NO')
let md = `# Direct secret-shield tests\n\n`
md += `- script sha256 (first 16): ${sha}\n- patterns.ts blob sha: ${blob}\n- Bun version: ${Bun.version}\n- seed: ${SEED}\n- cases: ${rows.length / 3} (x3 paths = ${rows.length} rows)\n`
md += `- covered = the full fake value is gone AND no 8-character run of its random segments survives (fixed public prefixes are not counted as secret).\n`
md += `- Not claimed: a recall figure; coverage of a family beyond the variants and forms tested; coverage of any untested cluster.\n\n`
md += `## Providers without a shield rule (catalog category secret, first label word, counts)\n\n`
md += top12.map(([n, c]) => `- ${n}: ${c}${unknownFormat.includes(n) ? ' (format unknown, skipped)' : ''}`).join('\n') + '\n\n'
for (const fam of families) {
  const fr = rows.filter(r => r.family === fam)
  md += `## ${fam}\n\n| variant | form | redact | redactDeep | redactBlocks | kinds (redact) |\n|---|---|---|---|---|---|\n`
  const keys = [...new Set(fr.map(r => `${r.variant}\u0000${r.form}`))]
  for (const k of keys) {
    const [v, f] = k.split('\u0000')
    const get = (p: PathName) => fr.find(r => r.variant === v && r.form === f && r.path === p)!
    md += `| ${v} | ${f} | ${cell(get('redact').covered)} | ${cell(get('redactDeep').covered)} | ${cell(get('redactBlocks').covered)} | ${get('redact').kinds.join(', ') || '-'} |\n`
  }
  const tot = (p: PathName) => `${fr.filter(r => r.path === p && r.covered).length}/${fr.filter(r => r.path === p).length}`
  md += `\ncovered: redact ${tot('redact')}, redactDeep ${tot('redactDeep')}, redactBlocks ${tot('redactBlocks')}\n\n`
}
const unc = rows.filter(r => !r.covered)
md += `## Uncovered cases (${unc.length} rows)\n\n`
md += unc.length ? unc.map(r => `- ${r.family} / ${r.variant} / ${r.form} / ${r.path}`).join('\n') + '\n' : 'none\n'
writeFileSync(join(OUT, '_direct.md'), md)
console.log(`cases=${rows.length / 3} rows=${rows.length} uncovered=${unc.length} out=${OUT}`)
console.log('providers: ' + top12.map(([n, c]) => `${n}:${c}`).join(' ') + (unknownFormat.length ? ` | format unknown: ${unknownFormat.join(',')}` : ''))
