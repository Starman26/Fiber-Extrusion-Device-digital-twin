import test from 'node:test'
import assert from 'node:assert/strict'
import { chartChanges, traceChange } from './chartChange.js'

const t = Array.from({ length: 900 }, (_, i) => i * 0.1)                    // 90 s at 10 Hz
const noise = (i) => Math.sin(i * 1.7) * 0.2                                 // repeatable "noise", +-0.2
const flat = t.map((_, i) => 95 + noise(i))
const step = t.map((time, i) => 95 + noise(i) + (time >= 60 ? 8 : 0))        // jumps 8 at 60 s
const small = t.map((time, i) => 95 + noise(i) + (time >= 60 ? 0.5 : 0))
const swing = t.map((time, i) => 95 + noise(i) + (time >= 60 ? 3 * Math.sign(Math.sin((time - 60) * 1.3)) : 0))

test('a trace that does not change is not marked', () => {
  assert.equal(traceChange(t, flat, 60), 0)
  assert.equal(traceChange(t, flat, NaN), 0)
})

test('a large step is fully red, a small one partly', () => {
  assert.equal(traceChange(t, step, 60), 1)
  const partial = traceChange(t, small, 60)
  assert.ok(partial > 0.05 && partial < 0.6, String(partial))
})

test('a trace that swings around the same level is marked too', () => {
  assert.ok(traceChange(t, swing, 60) > 0.8)
})

test('per chart: the most changed reading counts, setpoints do not', () => {
  const panels = {
    Temperature: { title: 'Temperature', series: [{ values: flat }, { values: step }] },
    Speed: { title: 'Speed', series: [{ values: flat }, { values: step, dashed: true }] },
  }
  assert.deepEqual(Object.keys(chartChanges(t, panels, 60)), ['Temperature'])
  assert.deepEqual(chartChanges(t, panels, null), {})
})

test('holes in the data are skipped', () => {
  const holes = step.map((v, i) => (i % 3 ? v : null))
  assert.equal(traceChange(t, holes, 60), 1)
})
