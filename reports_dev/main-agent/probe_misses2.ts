// Zero-width space, lone ESC and npmrc escaped quote on the janitor's shield. FAKE values; prints no values.
import { redact, redactJsonLine, redactText } from '../../hooks/secret-shield/patterns.ts'
import { redactAll } from '../../hooks/secret-shield/pipeline.ts'

const ALNUM = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
let seed = 23
const rand = (n: number): string => {
  let out = ''
  for (let i = 0; i < n; i++) {
    seed = (seed * 1103515245 + 12345) % 2147483648
    out += ALNUM[Math.floor((seed / 2147483648) * ALNUM.length)]
  }
  return out
}
const survives = (out: string, secret: string): boolean => {
  const bare = out.split(String.fromCharCode(0x200b)).join('')
  for (let i = 0; i + 12 <= secret.length; i++) if (bare.includes(secret.slice(i, i + 12))) return true
  return false
}
const parses = (s: string): boolean => {
  try {
    JSON.parse(s)
    return true
  } catch {
    return false
  }
}
const entries: [string, (t: string) => string][] = [
  ['redact', (t) => redact(t).text],
  ['redactText', (t) => redactText(t).text],
  ['redactJsonLine', (t) => redactJsonLine(t).text],
  ['redactAll', (t) => redactAll(t, []).text],
]
const gh = 'gh' + 'p_' + rand(36)
const sk = 'sk-' + rand(48)
const npm = 'npm' + '_' + rand(36)
const cut = gh.slice(0, 20) + String.fromCharCode(0x200b) + gh.slice(20)
const npmrc = '//registry.npmjs.org/:_authToken=' + npm
const cases: [string, string, string][] = [
  ['CONTROL github token', 'x ' + gh, gh],
  ['zero-width space inside token', 'x ' + cut, gh],
  ['sk key after a lone ESC byte', 'x ' + String.fromCharCode(27) + sk, sk],
  ['CONTROL npmrc token in json', JSON.stringify({ c: npmrc }), npm],
  ['npmrc token then escaped quote', JSON.stringify({ c: npmrc + '"' }), npm],
  ['unprefixed authToken then quote', JSON.stringify({ c: npmrc.replace('npm' + '_', '') + '"' }), npm.slice(4)],
]
for (const [name, text, secret] of cases) {
  const row = entries.map(([label, run]) => {
    const out = run(text)
    const json = parses(text) ? (parses(out) ? '' : '+BROKEN-JSON') : ''
    return `${label}=${survives(out, secret) ? 'VISIBLE' : 'hidden'}${json}`
  })
  console.log(name.padEnd(32), row.join(' '))
}
