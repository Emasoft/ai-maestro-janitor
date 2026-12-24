import { expect, test } from "claude-code/testing"

import { weakenedFile } from "../guards/pkg-guard"

// pnpm-workspace.yaml and .yarnrc.yml in forms of YAML that the guard's small reader cannot follow (TRDD-WUIN2IGF, wiring
// decision 3): an edit passes when it leaves every line that sets a guarded key as it was, and is refused when it does not.

/** Sound YAML, checked with PyYAML. */
const FORMS: Readonly<Record<string, string>> = {
  "nothing odd": "a: 1\n",
  "an anchor and an alias": "a: &x 1\nb: *x\n",
  "a flow map": "a: { b: 1 }\n",
  "a list over several lines": "a: [b,\n  c]\n",
  "a text over several lines": "a: b\n  c\n",
  "a merge key": "a: &x\n  b: 1\nc:\n  <<: *x\n",
  "a quoted text with an escape": 'a: "b\\nc"\n',
  "a tag": "a: !!str 1\n",
  "a value on the row under its key": "a:\n  b\n",
  "a block text": "a: |\n  b\n",
  "a folded text": "a: >-\n  b\n",
  "a list at the depth of its key": "a:\n- b: 'x'\n- \"y\"\n",
}
const PNPM = "pnpm-workspace.yaml"
const YARN = ".yarnrc.yml"
const SAFE = "minimumReleaseAge: 10080\ntrustPolicy: no-downgrade\nblockExoticSubdeps: true\n"
const verdict = (file: string, before: string, after: string): string | null => weakenedFile(file, before, after, 7200)

for (const [form, text] of Object.entries(FORMS)) {
  test(`${form}: a harmless line may be added anywhere beside a guarded setting`, () => {
    for (const [file, set] of [[PNPM, SAFE], [YARN, "enableScripts: false\n"], [YARN, "enableScripts: true\n"], [YARN, "httpTimeout: 60000\n"]] as const) {
      expect(verdict(file, set + text, `${set}${text}z: 1\n`)).toBeNull()
      expect(verdict(file, text + set, `z: 1\n${text}${set}`)).toBeNull()
      expect(verdict(file, text + set, `${text}z: 1\n${set}`)).toBeNull()
      expect(verdict(file, `${text}z:\n  - 'a/*'\n${set}`, `${text}z:\n  - 'a/*'\n  - "b/*" # it's\n${set}`)).toBeNull()
      expect(verdict(file, `${text}z:\n- 'a/*'\n${set}`, `${text}z:\n- 'a/*'\n- "b/*"\n${set}`)).toBeNull()
      expect(verdict(file, `${text}${set}  # one\n`, `${text}${set}  # two\n\n`)).toBeNull()
    }
  })

  test(`${form}: a changed or removed safe setting is refused`, () => {
    for (const [was, now] of [
      ["minimumReleaseAge: 10080\n", ""], ["minimumReleaseAge: 10080\n", "minimumReleaseAge: 10\n"], ["minimumReleaseAge:\n  10080\n", "minimumReleaseAge:\n  10\n"],
      ["trustPolicy: no-downgrade\n", ""], ["trustPolicy: no-downgrade\n", "trustPolicy: allow\n"], ["blockExoticSubdeps: true\n", ""], ["blockExoticSubdeps: true\n", "blockExoticSubdeps: false\n"],
      ["minimumReleaseAge: 10080\n", "# minimumReleaseAge: 10080\n"], ["minimumReleaseAge: 10080\n", "z:\n  minimumReleaseAge: 10080\n"],
    ] as const) for (const at of [(line: string) => line + text, (line: string) => text + line]) expect(verdict(PNPM, at(was), at(now)), `${was}to ${now}`).not.toBeNull()
    for (const [was, now] of [["enableScripts: false\n", "enableScripts: true\n"], ["", "enableScripts: true\n"], ["httpTimeout: 60000\n", "httpTimeout: 0\n"], ["", "httpTimeout: 0\n"]] as const) {
      for (const at of [(line: string) => line + text, (line: string) => text + line]) expect(verdict(YARN, at(was), at(now)), `${was}to ${now}`).not.toBeNull()
    }
  })
}

// Each keeps the guarded line letter by letter and changes what it means.
for (const [how, before, after] of [
  ["the anchor it points to", "n: &n 10080\nminimumReleaseAge: *n\n", "n: &n 10\nminimumReleaseAge: *n\n"],
  ["a second anchor of the same name", "n: &n 10080\nminimumReleaseAge: *n\n", "n: &n 10080\nm: &n 10\nminimumReleaseAge: *n\n"],
  ["the map a merge key takes in", "base: &b\n  minimumReleaseAge: 10080\n<<: *b\n", "base: &b\n  minimumReleaseAge: 10\n<<: *b\n"],
  ["the merge key itself", "base: &b\n  minimumReleaseAge: 10080\n<<: *b\n", "base: &b\n  minimumReleaseAge: 10080\n"],
  ["a quoted text opened above and closed below", "minimumReleaseAge: 10080\n", 'a: "\nminimumReleaseAge: 10080\nb: "\n'],
  ["the same with single quotes", "minimumReleaseAge: 10080\n", "a: '\nminimumReleaseAge: 10080\nb: '\n"],
  ["a list in brackets around it", "minimumReleaseAge: 10080\n", "a: [\nminimumReleaseAge: 10080\n]\n"],
  ["a map in braces around it", "minimumReleaseAge: 10080\n", "a: {\nminimumReleaseAge: 10080\n}\n"],
  ["a parent above it", "  minimumReleaseAge: 10080\n", "a:\n  minimumReleaseAge: 10080\n"],
  ["text that goes on below it", "trustPolicy: no-downgrade\n", "trustPolicy: no-downgrade\n  or not\n"],
  ["the end of the document above it", "a: 1\nminimumReleaseAge: 10080\n", "a: 1\n...\nminimumReleaseAge: 10080\n"],
  ["a second value below it", "minimumReleaseAge: 10080\na: &x 1\n", "minimumReleaseAge: 10080\na: &x 1\nminimumReleaseAge: 10\n"],
  ["a map in one line", "{minimumReleaseAge: 10080, a: 1}\n", "{minimumReleaseAge: 10, a: 1}\n"],
] as const) test(`refused although the line stays: ${how}`, () => { expect(verdict(PNPM, before, after)).not.toBeNull() })

test("a safe line that a quote takes in does not cover for an unsafe one", () => {
  expect(verdict(YARN, "a: 1\n", 'enableScripts: true\nq: "\nenableScripts: false\n"\n')).not.toBeNull()
  expect(verdict(YARN, 'q: "\nenableScripts: true\n"\n', "q: 1\nenableScripts: true\n")).not.toBeNull()
})

test("a safe line behind a quote that is never closed may not go either", () => {
  expect(verdict(PNPM, 'q: "\nminimumReleaseAge: 10080\n', 'q: "\n')).not.toBeNull()
})

test("quotes and brackets inside other text open nothing", () => {
  for (const text of ["a: it's\n", 'a: say "hi\n', "a: b # it's [\n", "a: b\n  \" more\n", 'a: |\n  "\n  [\n', "a:\n  - |\n    '\n", "a: b]\n", "# it's\n", "a: 'it''s'\n", 'a: "\\""\n', "a: ['b]', c]\n", 'a: {"b":"c}"}\n']) {
    // The guarded line below is seen as a line of its own: removing it is noticed, and a line beside it is not.
    expect(verdict(PNPM, `${text}minimumReleaseAge: 10080\n`, `${text}z: !!str 1\nminimumReleaseAge: 10080\n`), text).toBeNull()
    expect(verdict(PNPM, `${text}minimumReleaseAge: 10080\n`, text), text).not.toBeNull()
  }
})

test("a file that begins with --- is read like any other", () => {
  for (const start of ["---\n", "%YAML 1.1\n---\n", "--- # it's\n"]) {
    expect(verdict(PNPM, `${start}${SAFE}`, `${start}${SAFE}z: !!str 1\n`)).toBeNull()
    expect(verdict(PNPM, `${start}${SAFE}`, `${start}minimumReleaseAge: 10080\nblockExoticSubdeps: true\n`)).toContain("trustPolicy 'removed'")
    expect(verdict(YARN, start, `${start}enableScripts: true\n`)).toContain("enableScripts true")
  }
})

test("what is unsafe and plain to read stays refused in a file the reader cannot follow elsewhere", () => {
  expect(verdict(PNPM, "minimumReleaseAge: 10\na: &x 1\n", "minimumReleaseAge: 10\na: &x 1\nz: 1\n")).toContain("below threshold 7200 (was 10)")
})
