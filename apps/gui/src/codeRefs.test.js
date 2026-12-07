import test from 'node:test'
import assert from 'node:assert/strict'
import { BLOCKS, indented, matches, refAt, resolve, sessionSymbols, unresolved } from './codeRefs.js'

const SYMBOLS = [
  { ref: 'physical.measured_temperature', insert: '"temperature_filtered_C"', about: 'machine column', files: ['charts', 'charts_app'] },
  { ref: 'physical.heater_pwm', insert: '("heater_duty_pct", "heater_duty")', about: 'machine column', files: ['charts', 'charts_app'] },
  { ref: 'twin.measured_temperature', insert: '"temperature_filtered_C_twin"', about: 'free twin', files: ['charts', 'charts_app'] },
  { ref: 'twin.heater.T', insert: '"heater.T"', about: 'state', files: ['graph'] },
  { ref: 'twin.heater.K2', insert: '"heater.K2"', about: 'parameter', files: ['graph'] },
]

test('refAt: the @token the caret has just typed, not a decorator glued to a word or a string', () => {
  const text = 'Trace("x", @phys'
  assert.deepEqual(refAt(text, text.length), { start: 11, query: 'phys' })
  assert.deepEqual(refAt('x = @', 5), { start: 4, query: '' })
  assert.deepEqual(refAt('a@b', 3), null)
  assert.deepEqual(refAt('"@b"', 3), null)
  assert.deepEqual(refAt('Trace("x", @phys)', 17), null)
})

test('matches: by reference first, then by the column the name stands for', () => {
  assert.deepEqual(matches(SYMBOLS, 'twin.hea').map((s) => s.ref), ['twin.heater.T', 'twin.heater.K2'])
  assert.deepEqual(matches(SYMBOLS, 'temperature').map((s) => s.ref), ['physical.measured_temperature', 'twin.measured_temperature'])
  assert.deepEqual(matches(SYMBOLS, 'duty').map((s) => s.ref), ['physical.heater_pwm'])
  assert.equal(matches(SYMBOLS, '').length, SYMBOLS.length)
  assert.equal(matches(SYMBOLS, 'nothing').length, 0)
})

test('resolve replaces known references and leaves the others for the menu; unresolved lists them', () => {
  const code = 'Trace("a", @physical.heater_pwm, INK), @twin.heater.K2, @sync.k, @property'
  assert.equal(resolve(code, SYMBOLS), 'Trace("a", ("heater_duty_pct", "heater_duty"), INK), "heater.K2", @sync.k, @property')
  assert.deepEqual(unresolved(resolve(code, SYMBOLS)), ['@sync.k'])
  assert.deepEqual(unresolved('@dataclass\nclass A: pass'), [])
})

test('indented keeps the first line at the caret and indents the rest', () => {
  assert.equal(indented('a(\n    b,\n)', '    '), 'a(\n        b,\n    )')
  assert.equal(indented('one line', '  '), 'one line')
})

test('session columns become @session.<name> for the App panel editor', () => {
  assert.deepEqual(sessionSymbols(['t_s', 'ig_mm'])[1], { ref: 'session.ig_mm', insert: '"ig_mm"', about: 'column of the open session', files: ['charts_app'] })
  assert.deepEqual(sessionSymbols(null), [])
})

test('every preset block names its variables with @references of a known namespace', () => {
  for (const [file, blocks] of Object.entries(BLOCKS)) {
    assert.ok(blocks.length >= 2, file)
    for (const block of blocks) {
      const refs = unresolved(block.code)
      assert.ok(refs.length >= 1, `${file}: ${block.name}`)
      assert.equal([...block.code.matchAll(/@[\w.]+/g)].length, [...block.code.matchAll(/@(?:physical|twin|sync|signal|session)\.[\w.]+/g)].length, `${file}: ${block.name}`)
    }
  }
})
