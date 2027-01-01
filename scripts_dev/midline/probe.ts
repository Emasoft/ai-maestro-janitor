// Scratch probe (TRDD-BAQB9SYO): which secret-name assignments does plain redact() leave whole when they are not at a line start?
import { redact } from '../../hooks/secret-shield/patterns.ts'
const v = ['Zq8v', 'T3kL', '9mW2', 'pXr7'].join('')
const cases: Array<[string, string]> = [
  ['line start', 'password=' + v],
  ['export at line start', 'export DB_PASSWORD=' + v],
  ['yaml at line start', '  password: ' + v],
  ['cli long flag =', 'run --password=' + v],
  ['cli long flag space', 'run --password ' + v],
  ['env prefix after ;', 'echo ok; PASSWORD=' + v + ' ./run.sh'],
  ['env prefix mid-line', 'sudo API_KEY=' + v + ' node app.js'],
  ['after text and colon', 'config: api_key=' + v],
  ['quoted after text', 'set token="' + v + '" now'],
  ['json string value', '{"cmd": "PASSWORD=' + v + ' node app.js"}'],
  ['json pair', '{"password": "' + v + '"}'],
  ['url creds', 'https://admin:' + v + '@db.internal/x'],
  ['mysql -p', 'mysql -uroot -p' + v],
  ['Bearer quoted', 'Authorization: Bearer "' + v + '"'],
  ['two on one line', 'user=bob password=' + v],
]
for (const [name, text] of cases) {
  const out = redact(text).text
  console.log((out.includes(v) ? 'LEFT  ' : 'hidden') + '  ' + name)
}
