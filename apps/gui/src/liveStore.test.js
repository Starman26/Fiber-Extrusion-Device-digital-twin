import { test } from 'node:test'
import assert from 'node:assert/strict'
import { liveStore } from './liveStore.js'

const feed = (store, count) => {
  for (let i = 0; i < count; i++) store.push({ t: i, row: i < 5 ? { a: i } : { a: i, b: -i }, label: '' })
}

test('without a limit every row is kept', () => {
  const store = liveStore({ id: 'x' })
  feed(store, 1000)
  assert.equal(store.t.length, 1000)
  assert.equal(store.toData().rows, 1000)
})

test('with a limit the rows stay bounded, evenly spaced, from the first to the newest', () => {
  const store = liveStore({ id: 'x' }, 100)
  for (let i = 0; i < 5000; i++) {
    store.push({ t: i, row: { a: i }, label: '' })
    assert.ok(store.t.length <= 101)
    assert.equal(store.t[store.t.length - 1], i)
    assert.equal(store.t[0], 0)
  }
  assert.equal(store.total, 5000)
  const steps = new Set(store.t.slice(1, -1).map((t, i) => t - store.t[i]))
  assert.equal(steps.size, 1)
  assert.deepEqual(store.series.a, store.t)
})

test('a column that appears later stays aligned after thinning', () => {
  const store = liveStore({ id: 'x' }, 100)
  feed(store, 700)
  assert.equal(store.series.b.length, store.t.length)
  store.t.forEach((t, i) => assert.equal(store.series.b[i], t < 5 ? null : -t))
})
