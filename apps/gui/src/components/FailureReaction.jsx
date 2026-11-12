// Physical (5 s mean) vs free twin vs camera-synced twin, one band per injected fault.
import { useEffect, useMemo, useRef } from 'react'
import LineChart, { fmt } from './LineChart.jsx'

export const REACTION_VIEW = { id: 'reaction', label: 'Failure Reaction' }

const INK = '#1a1a1a'
const TWIN_FREE = '#1f5fbf'
const TWIN_SYNC = '#d08a00'
const SETPOINT = '#c8322b'
const IG = '#0e8a9c'
const SMOOTH_S = 5
const PRE_S = 15     // s, baseline before each fault
const POST_S = 60    // s, reaction = mean over the last POST_S of the fault

const FAULT_COLORS = {
  feed_slip: '#8e5cc7',
  encoder_missed: '#3d84c6',
  bearing_wear: '#2f9e64',
  heater_degraded: '#d08a00',
  fan_degraded: '#c8322b',
  thermistor_drift: '#a8a81e',
  nozzle_clog: '#7a4b2a',
  belt_slip: '#3c3489',
  camera_bias: '#0e8a9c',
  camera_dropout: '#6b6b70',
}
const SPARE = ['#b5179e', '#0f6e56', '#993c1d', '#5b6cff']

export function faultColor(kind, i = 0) {
  return FAULT_COLORS[kind] || SPARE[i % SPARE.length]
}

function lowerBound(arr, x) {
  let lo = 0
  let hi = arr.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (arr[mid] < x) lo = mid + 1
    else hi = mid
  }
  return lo
}

// Centered moving mean over SMOOTH_S, keeps gaps.
function smooth(t, values, keep = Number.isFinite) {
  if (!values?.some(keep)) return null
  const n = values.length
  const dt = n > 1 ? Math.max(1e-3, (t[n - 1] - t[0]) / (n - 1)) : 0.1
  const half = Math.max(1, Math.round(SMOOTH_S / dt / 2))
  const out = new Array(n).fill(null)
  let sum = 0
  let count = 0
  const ok = (i) => keep(values[i])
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

function meanBetween(t, values, a, b) {
  if (!values) return NaN
  let sum = 0
  let count = 0
  for (let i = lowerBound(t, a); i < t.length && t[i] <= b; i++) {
    const v = values[i]
    if (Number.isFinite(v)) { sum += v; count++ }
  }
  return count ? sum / count : NaN
}

function change(t, values, fault) {
  const post0 = Math.max(fault.t0, fault.t1 - POST_S)
  return meanBetween(t, values, post0, fault.t1) - meanBetween(t, values, fault.t0 - PRE_S, fault.t0)
}

const line = (name, values, color, extra = {}) => (values?.some(Number.isFinite) ? { name, values, color, ...extra } : null)

function useScale(ref) {
  useEffect(() => {
    const el = ref.current
    if (!el) return undefined
    const set = () => el.style.setProperty('--plot-scale', String((el.clientWidth || 640) / 640))
    set()
    const observer = new ResizeObserver(set)
    observer.observe(el)
    return () => observer.disconnect()
  }, [ref])
}

export default function FailureReaction({ session, cut, trimmed, cursor, follow, onSeek, onRangeChange, onZoom, header }) {
  const stackRef = useRef(null)
  useScale(stackRef)
  const { t, faults } = session
  const tw = session.twin || {}

  const panels = useMemo(() => {
    const cam = smooth(t, session.diameter, (v) => Number.isFinite(v) && v > 0.05)
    const ig = smooth(t, session.diameterIg, (v) => Number.isFinite(v) && v > 0.1)
    return [
      { id: 'heater', title: 'Heater duty', unit: '%', phys: session.duty, twin: tw.heaterDuty, series: [
        line('physical (5 s mean)', smooth(t, session.duty), INK),
        line('twin free', tw.heaterDuty, TWIN_FREE),
      ] },
      { id: 'temp', title: 'Temperature reading', unit: '°C', phys: session.filtered, twin: tw.temperature, series: [
        line('physical (5 s mean)', smooth(t, session.filtered), INK),
        line('twin free', tw.temperature, TWIN_FREE),
        line('setpoint', session.setpoint, SETPOINT, { dashed: true }),
      ] },
      { id: 'sduty', title: 'Spool duty', unit: '%', phys: session.spoolerDuty, twin: tw.spoolerDuty, series: [
        line('physical (5 s mean)', smooth(t, session.spoolerDuty), INK),
        line('twin free', tw.spoolerDuty, TWIN_FREE),
      ] },
      { id: 'rpm', title: 'Spool rpm (measured)', unit: 'rpm', phys: session.spooler, twin: tw.spooler, series: [
        line('physical (5 s mean)', smooth(t, session.spooler), INK),
        line('twin free', tw.spooler, TWIN_FREE),
        line('setpoint', session.spoolerSet, SETPOINT, { dashed: true }),
      ] },
      { id: 'diam', title: 'Diameter', unit: 'mm', phys: cam || ig, twin: tw.diameter, series: [
        line(ig ? 'camera (5 s mean)' : 'physical (5 s mean)', cam, INK),
        line('IG-028 (5 s mean)', ig, IG, { dashed: true }),
        line('twin free', tw.diameter, TWIN_FREE),
        line('twin synced', tw.diameterSync, TWIN_SYNC, { dashed: true }),
      ] },
    ].map((panel) => ({ ...panel, series: panel.series.filter(Boolean) })).filter((panel) => panel.series.length)
  }, [session, t, tw])

  const bands = useMemo(() => faults.map((f, i) => ({ t0: f.t0, t1: f.t1, color: faultColor(f.kind, i), label: f.kind })), [faults])
  const plain = useMemo(() => bands.map(({ label, ...band }) => band), [bands])

  const table = useMemo(() => faults.map((f) => ({
    ...f,
    cells: panels.map((panel) => ({ id: panel.id, phys: change(t, panel.phys, f), twin: change(t, panel.twin, f) })),
  })), [faults, panels, t])

  const span = (a, b) => onZoom(Math.max(t[0], a - 60), Math.min(t[t.length - 1], b + 60))
  const all = () => span(faults[0].t0, faults[faults.length - 1].t1)
  const range = trimmed ? [cut.t0, cut.t1] : null

  return (
    <section className="playback-section reaction-section">
      {header}
      <div className="reaction-faults">
        <button type="button" className="playback-pill" onClick={all}>All faults</button>
        {faults.map((f, i) => (
          <button key={`${f.kind}${f.t0}`} type="button" className="playback-pill reaction-chip" onClick={() => span(f.t0, f.t1)}
            title={`${f.t0.toFixed(0)}-${f.t1.toFixed(0)} s`}>
            <span className="reaction-swatch" style={{ background: faultColor(f.kind, i) }} />
            {f.kind} · {((f.t1 - f.t0) / 60).toFixed(1)} min
          </button>
        ))}
      </div>
      <div className="reaction-stack" ref={stackRef}>
        {panels.map((panel, k) => (
          <div className="reaction-chart" key={panel.id}>
            <LineChart
              title={panel.title}
              unit={panel.unit}
              t={t}
              series={panel.series}
              height={150}
              xRange={range}
              cursorIndex={cursor}
              reveal={follow}
              onSeek={onSeek}
              onRangeChange={onRangeChange}
              bands={k === 0 ? bands : plain}
              dimFuture={false}
            />
          </div>
        ))}
      </div>
      <div className="reaction-table-wrap">
        <table className="reaction-table">
          <caption>
            Reaction per fault: mean of the last {POST_S} s of the fault minus the {PRE_S} s before it (physical / twin free)
          </caption>
          <thead>
            <tr>
              <th>Fault</th>
              {panels.map((panel) => <th key={panel.id}>Δ {panel.title.toLowerCase()} ({panel.unit})</th>)}
            </tr>
          </thead>
          <tbody>
            {table.map((row, i) => (
              <tr key={`${row.kind}${row.t0}`} onClick={() => span(row.t0, row.t1)}>
                <th>
                  <span className="reaction-swatch" style={{ background: faultColor(row.kind, i) }} />
                  {row.kind}
                </th>
                {row.cells.map((c) => (
                  <td key={c.id}>
                    <span className="reaction-phys">{Number.isFinite(c.phys) ? fmt(c.phys) : '-'}</span>
                    {' / '}
                    <span className="reaction-twin">{Number.isFinite(c.twin) ? fmt(c.twin) : '-'}</span>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
