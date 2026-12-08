// Turns a dashboard (digital_twin_modeler Dashboard.compile(), declared in twin/charts) and the columns of a run
// into the panels LineChart draws. No React and no imports: tested with node --test.

const hasData = (values) => Boolean(values) && values.some(Number.isFinite)

// First alias in the data; with needData, the first one that has a value
const pick = (series, names, needData = false) => (names || []).find((name) => (needData ? hasData(series[name]) : series[name])) ?? null

// Centered moving mean over `seconds`; gaps stay gaps
export function smooth(t, values, seconds) {
  const n = values.length
  const dt = n > 1 ? Math.max(1e-3, (t[n - 1] - t[0]) / (n - 1)) : 0.1
  const half = Math.max(1, Math.round(seconds / dt / 2))
  const out = new Array(n).fill(null)
  const ok = (i) => Number.isFinite(values[i])
  let sum = 0
  let count = 0
  for (let i = 0; i < Math.min(n, half); i++) if (ok(i)) { sum += values[i]; count++ }
  for (let i = 0; i < n; i++) {
    const add = i + half
    const drop = i - half - 1
    if (add < n && ok(add)) { sum += values[add]; count++ }
    if (drop >= 0 && ok(drop)) { sum -= values[drop]; count-- }
    if (ok(i) && count) out[i] = sum / count
  }
  return out
}

function held(values) {
  const out = values.slice()
  let last = NaN
  for (let i = 0; i < out.length; i++) {
    if (Number.isFinite(out[i])) last = out[i]
    else if (Number.isFinite(last)) out[i] = last
  }
  return out
}

function merged(series, names) {
  const columns = names.map((name) => series[name]).filter(Boolean)
  if (!columns.length) return null
  return columns[0].map((_, i) => {
    for (const column of columns) if (Number.isFinite(column[i])) return column[i]
    return NaN
  })
}

// The trace's column prepared as declared (merge, hold, above), before smoothing. null when it is not in the data.
export function sourceValues(trace, series, needData = false) {
  if (trace.only_with && !pick(series, trace.only_with, true)) return null
  if (trace.unless && pick(series, trace.unless, true)) return null
  let values = trace.merge ? merged(series, trace.source) : series[pick(series, trace.source, needData)]
  if (!values || (needData && !hasData(values))) return null
  if (trace.hold) values = held(values)
  if (trace.above !== undefined) {
    values = values.map((v) => (Number.isFinite(v) && v > trace.above ? v : null))
    if (!values.some((v) => v !== null)) return null
  }
  return values
}

// A physical system is attached when the rows carry the shadow twin's columns next to the device's
export function isShadowed(series) {
  return Object.keys(series || {}).some((name) => name.endsWith('_twin') || name.endsWith('_sync'))
}

const CHANGES = ['temperature_filtered_C', 'heater_duty_pct', 'spooler_rpm', 'spooler_duty_pct', 'diameter_mm']

/** Adds <column>_change, row by row: with a FrED the machine minus its twin, alone the run minus its healthy copy. */
export function withChanges(series) {
  if (!series) return series
  const shadowed = isShadowed(series)
  const out = { ...series }
  for (const name of CHANGES) {
    const reference = series[!shadowed ? `${name}_healthy` : name === 'diameter_mm' ? 'fiber_diameter_mm_twin' : `${name}_twin`]
    if (!series[name] || !reference) continue
    const floor = name === 'diameter_mm' ? 0.05 : -Infinity // below it the camera sees no fiber
    out[`${name}_change`] = series[name].map((v, i) => (
      Number.isFinite(v) && Number.isFinite(reference[i]) && v > floor && reference[i] > floor ? v - reference[i] : null))
  }
  return out
}

function traceValues(trace, series, { onTarget, needData, t }) {
  if (trace.style === 'points') {
    if ((trace.only_with && !pick(series, trace.only_with, true)) || (trace.unless && pick(series, trace.unless, true))) return null
    const src = series[pick(series, trace.source, needData)]
    if (!src) return null
    const count = trace.fresh ? series[trace.fresh] : null
    const target = onTarget && trace.near ? series[pick(series, trace.near.source)] : null
    return src.map((v, i) => {
      if (!Number.isFinite(v)) return null
      const fresh = count ? (i === 0 || count[i] !== count[i - 1]) : (i === 0 || v !== src[i - 1])
      if (!fresh) return null
      if (target && !(Number.isFinite(target[i]) && Math.abs(v - target[i]) <= trace.near.tolerance)) return null
      return v
    })
  }
  const values = sourceValues(trace, series, needData)
  return values && trace.smooth && t ? smooth(t, values, trace.smooth) : values
}

// [{ title, unit, unitRight, section, replace, companion, hasNear, series: [{ name, values, color, dashed?, axis?, kind?, views, role?, source? }] }]
// One entry per chart with at least one trace in the data, in dashboard order.
// needData: leave out the traces whose column is empty (saved sessions); t: time column, needed by smoothed traces.
export function buildPanels(spec, series, { onTarget = false, needData = false, t = null } = {}) {
  if (!spec || !series) return []
  const shadowed = isShadowed(series)
  const panels = []
  for (const section of spec.sections || []) {
    for (const chart of section.charts || []) {
      const items = []
      for (const trace of chart.traces || []) {
        const values = traceValues(trace, series, { onTarget, needData, t })
        if (!values) continue
        const item = { name: trace.label, values, color: trace.color, views: shadowed ? trace.views : trace.alone }
        if (trace.style === 'dashed') item.dashed = true
        if (trace.style === 'points') item.kind = 'points'
        if (trace.axis === 'right') item.axis = 'right'
        if (trace.near && pick(series, trace.near.source)) item.near = true
        if (trace.role) { item.role = trace.role; item.source = sourceValues(trace, series, needData) }
        items.push(item)
      }
      if (items.length) {
        panels.push({ title: chart.title, unit: chart.unit, unitRight: chart.unit_right || '', section: section.title,
          replace: chart.replace || {}, companion: chart.companion || '',
          hasNear: items.some((item) => item.near), series: items })
      }
    }
  }
  return panels
}

export const inView = (series, view) => (series || []).filter((item) => !item.views || item.views.includes(view))

// Text if the object cannot be a dashboard, else ''
export function specProblem(spec) {
  if (!spec || !Array.isArray(spec.sections) || !Array.isArray(spec.views)) return 'the dashboard has no sections or views'
  for (const section of spec.sections) {
    if (!Array.isArray(section.charts)) return `section ${section.title} has no charts list`
    for (const chart of section.charts) {
      if (!chart.title || !Array.isArray(chart.traces)) return 'a chart has no title or traces'
    }
  }
  return ''
}
