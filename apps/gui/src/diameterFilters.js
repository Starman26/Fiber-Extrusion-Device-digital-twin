// Diameter masks used by the gauge and the chart veil.
// on target: within 0.05 mm of the setpoint. anomaly: isolated spike.
// steps: drop from above 0.1 mm to about 0 (fiber broke or extrusion stopped).

export const TARGET_TOL_MM = 0.05
const STEP_FROM_MM = 0.1
const STEP_TO_MM = 0.02
const STEP_MIN_S = 0.3
const STEP_LOOKBACK_S = 1.5
const STEP_LEAD_S = 3

function median(sorted) {
  const n = sorted.length
  const mid = n >> 1
  return n % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2
}

function holdFinite(values) {
  if (!values) return []
  const out = values.slice()
  let last = NaN
  for (let i = 0; i < out.length; i++) {
    if (Number.isFinite(out[i])) last = out[i]
    else if (Number.isFinite(last)) out[i] = last
  }
  return out
}

function above(v) {
  return Number.isFinite(v) && v > STEP_FROM_MM
}

function gone(v) {
  return !Number.isFinite(v) || v <= STEP_TO_MM
}

function lastAbove(trace, t, i) {
  for (let k = i - 1; k >= 0 && t[i] - t[k] <= STEP_LOOKBACK_S; k--) {
    if (above(trace[k])) return k
    if (gone(trace[k])) return -1
  }
  return -1
}

function localLevel(trace, lo, hi) {
  const vals = []
  for (let i = lo; i < hi; i++) {
    const v = trace[i]
    if (above(v)) vals.push(v)
  }
  if (vals.length < 4) return null
  vals.sort((a, b) => a - b)
  const med = median(vals)
  const dev = vals.map((v) => Math.abs(v - med)).sort((a, b) => a - b)
  return { med, mad: median(dev) }
}

export function countFlags(mask) {
  if (!mask) return 0
  let n = 0
  for (let i = 0; i < mask.length; i++) n += mask[i]
  return n
}

export function countRuns(mask) {
  if (!mask) return 0
  let n = 0
  let prev = 0
  for (let i = 0; i < mask.length; i++) {
    if (mask[i] && !prev) n += 1
    prev = mask[i]
  }
  return n
}

export function classifyDiameter(t, trace, setpoint) {
  const n = t?.length ?? 0
  const target = new Uint8Array(n)
  const anomaly = new Uint8Array(n)
  const steps = new Uint8Array(n)
  const set = holdFinite(setpoint)
  let hasSetpoint = false
  for (let i = 0; i < n; i++) {
    const d = trace?.[i]
    const s = set[i]
    if (Number.isFinite(s) && s > STEP_TO_MM) hasSetpoint = true
    if (Number.isFinite(d) && d > STEP_TO_MM && Number.isFinite(s) && s > STEP_TO_MM && Math.abs(d - s) <= TARGET_TOL_MM) {
      target[i] = 1
    }
  }

  let i = 0
  while (i < n) {
    if (!gone(trace?.[i])) { i += 1; continue }
    const prev = lastAbove(trace, t, i)
    if (prev < 0) { i += 1; continue }
    let k = i
    while (k < n && !above(trace[k])) k += 1
    const endT = k < n ? t[k] : t[n - 1]
    const span = endT - t[i]
    const reachesEnd = k >= n
    if (!reachesEnd && span < STEP_MIN_S && k - i < 2) { i = Math.max(i + 1, k); continue }
    steps[prev] = 1
    for (let p = i; p < k; p++) steps[p] = 1
    i = Math.max(k, i + 1)
  }

  const dt = n > 1 ? (t[n - 1] - t[0]) / (n - 1) : 0.1
  const radius = Math.max(5, Math.min(80, Math.round(2 / (dt || 0.1))))
  for (let p = 0; p < n; p++) {
    const v = trace?.[p]
    if (!above(v) || steps[p]) continue
    const left = localLevel(trace, Math.max(0, p - radius), p)
    const right = localLevel(trace, p + 1, Math.min(n, p + 1 + radius))
    if (!left || !right) continue
    if (Math.abs(left.med - right.med) > 0.05) continue
    const base = (left.med + right.med) / 2
    const scale = Math.max(left.mad, right.mad, 0.005)
    if (Math.abs(v - base) > Math.max(0.04, 3.5 * 1.4826 * scale)) anomaly[p] = 1
  }

  return { target, anomaly, steps, hasSetpoint }
}

function focusIntervals(t, mask, lead, tail, bridge) {
  const n = t.length
  const raw = []
  let i = 0
  while (i < n) {
    if (!mask[i]) { i += 1; continue }
    const a = t[i]
    while (i < n && mask[i]) i += 1
    const end = i < n ? t[i] : t[n - 1]
    const b = end > a ? end : a + 0.2
    raw.push([Math.max(t[0], a - lead), Math.min(t[n - 1], b + tail)])
  }
  raw.sort((p, q) => p[0] - q[0])
  const merged = []
  for (const iv of raw) {
    const prev = merged[merged.length - 1]
    if (prev && iv[0] <= prev[1] + bridge) prev[1] = Math.max(prev[1], iv[1])
    else merged.push([iv[0], iv[1]])
  }
  return merged
}

// Time ranges to dim (everything outside the match), with a little context around steps and spikes.
export function dimIntervals(t, mask, mode) {
  if (!t?.length || !mask) return []
  const lead = mode === 'steps' ? STEP_LEAD_S : mode === 'anomaly' ? 2 : 0
  const tail = mode === 'anomaly' ? 2 : 0
  const bridge = mode === 'target' ? 0.4 : 0
  const focus = focusIntervals(t, mask, lead, tail, bridge)
  if (!focus.length) return [[t[0], t[t.length - 1]]]
  const dim = []
  let cursor = t[0]
  for (const [a, b] of focus) {
    if (a > cursor + 1e-6) dim.push([cursor, a])
    cursor = Math.max(cursor, b)
  }
  if (cursor < t[t.length - 1] - 1e-6) dim.push([cursor, t[t.length - 1]])
  return dim
}

export function flaggedNear(t, mask, index, half) {
  if (!mask || index < 0 || index >= mask.length) return false
  if (mask[index]) return true
  if (!(half > 0)) return false
  for (let k = index - 1; k >= 0 && t[index] - t[k] <= half; k--) if (mask[k]) return true
  for (let k = index + 1; k < t.length && t[k] - t[index] <= half; k++) if (mask[k]) return true
  return false
}
