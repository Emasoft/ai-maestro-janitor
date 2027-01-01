import { describe, expect, test } from 'claude-code/testing'

describe('mods-probe', () => {
  test('a probe command answers at once and only schedules its work', async ($, on) => {
    on('command.register', ($, e) => ({ value: { command: e.name } }))
    const r = await $.command.run({
      command: 'probe-esc',
      args: '',
      origin: { kind: 'composer' },
      presentation: { isFullscreen: false, columns: 80 },
    })
    expect(r.text).toContain('probe-esc scheduled')
  })
})
