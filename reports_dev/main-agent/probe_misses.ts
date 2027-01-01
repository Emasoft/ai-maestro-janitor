// Which redaction entry points hide each shape, with controls. FAKE values built at run time; prints no values.
import { redact, redactBlocks, redactJsonLine, redactText } from '../../hooks/secret-shield/patterns.ts'

const LETTERS = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
const ALNUM = LETTERS + '0123456789'
let seed = 11
const rand = (n: number, alphabet: string): string => {
  let out = ''
  for (let i = 0; i < n; i++) {
    seed = (seed * 1103515245 + 12345) % 2147483648
    out += alphabet[Math.floor((seed / 2147483648) * alphabet.length)]
  }
  return out
}
// VISIBLE if any 12-character piece of the value survives, so a partial replacement does not read as hidden.
const survives = (out: string, secret: string): boolean => {
  for (let i = 0; i + 12 <= secret.length; i++) if (out.includes(secret.slice(i, i + 12))) return true
  return false
}

const aws = rand(40, ALNUM)
const sk = 'sk-' + rand(48, ALNUM)
const hf = 'hf_' + rand(34, LETTERS)
const gh = 'gh' + 'p_' + rand(36, ALNUM)
const bearer = rand(40, LETTERS)
const bs = String.fromCharCode(92)
const awsLine = 'AWS_SECRET_' + 'ACCESS_KEY=' + aws
const cases: [string, string, string][] = [
  ['CONTROL aws after a real newline', 'x\n' + awsLine, aws],
  ['aws after literal backslash-n', 'x' + bs + 'n' + awsLine, aws],
  ['CONTROL sk key after a space', 'key ' + sk + ' end', sk],
  ['sk key glued to an underscore', 'my_key_' + sk + ' end', sk],
  ['sk key glued to a letter', 'key' + sk + ' end', sk],
  ['CONTROL hf key after a space', 'key ' + hf + ' end', hf],
  ['hf key glued to a letter', 'key' + hf + ' end', hf],
  ['hf key glued to an underscore', 'my_key_' + hf + ' end', hf],
  ['CONTROL github token after real newline', 'x\n' + gh, gh],
  ['github token in serialized json text', JSON.stringify({ stdout: 'x\n' + gh }), gh],
  ['CONTROL bearer in plain text', 'Authorization: Bearer ' + bearer, bearer],
  ['bearer in escaped json', JSON.stringify({ h: JSON.stringify({ Authorization: 'Bearer ' + bearer }) }), bearer],
]
const entries: [string, (text: string) => string][] = [
  ['redact', (t) => redact(t).text],
  ['redactText', (t) => redactText(t).text],
  ['redactJsonLine', (t) => redactJsonLine(t).text],
  ['redactBlocks', (t) => JSON.stringify(redactBlocks([{ type: 'text', text: t }]).content)],
]
for (const [name, text, secret] of cases) {
  console.log(name.padEnd(40), entries.map(([label, run]) => `${label}=${survives(run(text), secret) ? 'VISIBLE' : 'hidden'}`).join(' '))
}

// Line numbers and hit kinds only, for the finding the commit hook reported on a tracked card.
const card = process.argv[2]
if (card) {
  const lines = (await Bun.file(card).text()).split('\n')
  lines.forEach((line, i) => {
    const kinds = Object.keys(redactText(line).hits)
    if (kinds.length) console.log(`card line ${i + 1}: ${kinds.join(',')} | redacted line: ${redactText(line).text}`)
  })
}
