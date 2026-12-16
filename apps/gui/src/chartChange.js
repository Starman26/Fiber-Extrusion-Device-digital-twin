// How much a chart has changed since a failure started: 0 (as before) to 1 (a large change). Used to tint in red the
// charts that react while a failure is on. Only what the chart itself draws is used, so it says nothing a viewer
// could not see with their own eyes.
//
// Each trace is compared with itself: the BASE_S seconds before the failure against the last RECENT_S seconds. What
// counts is how far the level moved and how much wider the trace swings, measured against its own normal spread.
const BASE_S = 30
const RECENT_S = 10
const FULL = 6 // a change of this many normal spreads is fully red

function firstAtLeast(t, x) {
  let lo = 0
  let hi = t.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (t[mid] < x) lo = mid + 1
    else hi = mid
  }
  return lo
}

function stats(values, i0, i1) {
  let n = 0
  let sum = 0
  let sq = 0
  let lo = Infinity
  let hi = -Infinity
  for (let i = i0; i < i1; i += 1) {
    const v = values[i]
    if (v === null || v === undefined || !Number.isFinite(v)) continue
    n += 1
    sum += v
    sq += v * v
    if (v < lo) lo = v
    if (v > hi) hi = v
  }
  if (n < 3) return null
  const mean = sum / n
  return { mean, sd: Math.sqrt(Math.max(0, sq / n - mean * mean)), range: hi - lo }
}

/** Change of one trace since the failure started at time `since` (same clock as t): 0 to 1. */
export function traceChange(t, values, since) {
  if (!t?.length || !values?.length || !Number.isFinite(since)) return 0
  const end = Math.min(t.length, values.length)
  const iStart = firstAtLeast(t, since)
  const base = stats(values, firstAtLeast(t, since - BASE_S), iStart)
  const recent = stats(values, Math.max(iStart, firstAtLeast(t, t[end - 1] - RECENT_S)), end)
  if (!base || !recent) return 0
  // the normal spread of the trace; never below 0.2 % of its level, so a flat trace does not light up on rounding
  const spread = Math.max(base.sd, base.range / 4, Math.abs(base.mean) * 0.002, 1e-6)
  const moved = Math.abs(recent.mean - base.mean)
  const wider = Math.max(0, recent.range - base.range) / 2
  return Math.max(0, Math.min(1, (Math.max(moved, wider) / spread - 1) / (FULL - 1)))
}

/** {chart title: change 0-1} for the panels of a dashboard (TwinCharts' shown panels). Empty with no failure. */
export function chartChanges(t, panels, since) {
  const out = {}
  if (!Number.isFinite(since)) return out
  for (const panel of Object.values(panels || {})) {
    let most = 0
    for (const item of panel.series || []) {
      if (item.role || item.dashed) continue // setpoints and targets are not readings
      most = Math.max(most, traceChange(t, item.values, since))
    }
    if (most > 0.02) out[panel.title] = most
  }
  return out
}
