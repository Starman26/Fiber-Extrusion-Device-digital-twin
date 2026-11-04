import test from 'node:test'
import assert from 'node:assert/strict'
import { classifyDiameter, countFlags, countRuns, dimIntervals } from './diameterFilters.js'

function series(n, fn) {
  const t = []
  const d = []
  const s = []
  for (let i = 0; i < n; i++) {
    t.push(i * 0.1)
    const row = fn(i, i * 0.1)
    d.push(row.d)
    s.push(row.s)
  }
  return { t, d, s }
}

test('on target is within 0.05 mm of the setpoint', () => {
  const { t, d, s } = series(80, (i) => ({ d: i === 10 ? 0.5 : 0.35, s: 0.35 }))
  const marks = classifyDiameter(t, d, s)
  assert.equal(marks.hasSetpoint, true)
  assert.equal(marks.target[0], 1)
  assert.equal(marks.target[10], 0)
  assert.equal(marks.anomaly[10], 1)
  assert.equal(countFlags(marks.anomaly), 1)
})

test('a level change is not an anomaly', () => {
  const { t, d, s } = series(120, (i) => ({ d: i < 60 ? 0.3 : 0.5, s: 0.3 }))
  const marks = classifyDiameter(t, d, s)
  assert.equal(countFlags(marks.anomaly), 0)
})

test('a drop from above 0.1 mm to 0 is a step', () => {
  const { t, d, s } = series(100, (i) => ({ d: i < 60 ? 0.4 : 0, s: 0.4 }))
  const marks = classifyDiameter(t, d, s)
  assert.equal(countRuns(marks.steps), 1)
  assert.equal(marks.steps[59], 1)
  assert.equal(marks.steps[60], 1)
  assert.equal(marks.steps[99], 1)
  assert.equal(marks.steps[0], 0)
  const dim = dimIntervals(t, marks.steps, 'steps')
  assert.equal(dim.length, 1)
  assert.ok(dim[0][1] < t[59])
  assert.ok(dim[0][1] > t[59] - 3.1)
})

test('a single zero sample is not a break', () => {
  const { t, d, s } = series(40, (i) => ({ d: i === 20 ? 0 : 0.35, s: 0.35 }))
  const marks = classifyDiameter(t, d, s)
  assert.equal(countRuns(marks.steps), 0)
})

test('an anomaly keeps a short window bright', () => {
  const { t, d, s } = series(200, (i) => ({ d: i === 100 ? 0.9 : 0.35, s: 0.35 }))
  const marks = classifyDiameter(t, d, s)
  assert.equal(marks.anomaly[100], 1)
  const dim = dimIntervals(t, marks.anomaly, 'anomaly')
  assert.equal(dim.some(([a, b]) => a <= 10 && b >= 10), false)
  assert.ok(dim[0][1] <= 8.05)
  assert.ok(dim[dim.length - 1][0] >= 11.9)
})

test('dim covers the whole session when nothing matches', () => {
  const t = [0, 1, 2]
  const dim = dimIntervals(t, new Uint8Array(3), 'target')
  assert.deepEqual(dim, [[0, 2]])
})
