// Rows of a live run kept for the screen. A FrED run keeps at most LIVE_ROWS: the whole run is in its file.
export const LIVE_ROWS = 8000

/** Collects the rows of a live run. Past `limit` it keeps every 2nd, 4th... row, plus always the newest one. */
export function liveStore(head, limit = Infinity) {
  const store = { id: head.id, machine: head.machine, groups: head.groups, t_end: head.t_end, t: [], series: {}, labels: [], last: null, total: 0 }
  let stride = 1
  let extra = false
  store.push = (msg) => {
    const row = msg.row
    if (extra) {
      store.t.pop()
      for (const values of Object.values(store.series)) values.pop()
    }
    extra = store.total % stride !== 0
    store.total += 1
    const n = store.t.length
    for (const key of Object.keys(row)) {
      if (!store.series[key]) store.series[key] = new Array(n).fill(null)
      store.series[key].push(row[key])
    }
    for (const key of Object.keys(store.series)) if (store.series[key].length < n + 1) store.series[key].push(null)
    store.t.push(msg.t)
    if (msg.label !== store.last) { store.labels.push({ t: msg.t, label: msg.label }); store.last = msg.label }
    if (!extra && store.t.length > limit && store.t.length % 2 === 1) {
      const every2nd = (values) => values.filter((_, i) => i % 2 === 0)
      store.t = every2nd(store.t)
      for (const key of Object.keys(store.series)) store.series[key] = every2nd(store.series[key])
      stride *= 2
    }
  }
  store.toData = (tail = {}) => {
    const series = {}
    for (const [key, values] of Object.entries(store.series)) series[key] = values.slice()
    const t = store.t.slice()
    return {
      ok: true, format: 'twin', model: 'twin', machine: store.machine, id: store.id, live: true, events: [], epoch_start: null,
      groups: store.groups, t, series, labels: store.labels.slice(), rows: store.total, duration: t.length ? t[t.length - 1] - t[0] : 0,
      ...tail,
    }
  }
  return store
}
