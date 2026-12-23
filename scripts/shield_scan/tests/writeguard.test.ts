// Real-bun test of the git-operation check (janitor#454): a failed check must say why. It runs real git on a throwaway folder whose .git file points nowhere.

import { expect, spyOn, test } from 'bun:test'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { gitOperation } from '../writeguard.ts'

test('a failed git check answers failed and writes the exit status, signal and git message to stderr, once per repo', () => {
  const root = mkdtempSync(join(tmpdir(), 'writeguard-'))
  const written: string[] = []
  const stderr = spyOn(process.stderr, 'write').mockImplementation((chunk) => (written.push(String(chunk)), true))
  try {
    writeFileSync(join(root, '.git'), `gitdir: ${join(root, 'no-such-git-dir')}\n`)
    writeFileSync(join(root, 'a.txt'), 'x\n')
    expect(gitOperation(join(root, 'a.txt'))).toBe('failed')
    expect(gitOperation(join(root, 'a.txt'))).toBe('failed')
    expect(written.length).toBe(1)
    expect(written[0]).toContain('exit status 128')
    expect(written[0]).toContain('signal null')
    // Only the start: the rest of the sentence differs between git versions.
    expect(written[0]).toContain('stderr: fatal: ')
  } finally {
    stderr.mockRestore()
    rmSync(root, { recursive: true, force: true })
  }
})
