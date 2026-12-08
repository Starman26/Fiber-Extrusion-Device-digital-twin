// Physical vs free twin vs camera-synced twin, one band per injected fault. Charts from twin/charts.
import { useEffect, useMemo, useRef } from 'react'
import LineChart, { fmt } from './LineChart.jsx'
import { buildPanels } from '../chartSpec.js'

export const REACTION_VIEW = { id: 'reaction', label: 'Failure Reaction' }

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

export function change(t, values, fault) {
  const post0 = Math.max(fault.t0, fault.t1 - POST_S)
  return meanBetween(t, values, post0, fault.t1) - meanBetween(t, values, fault.t0 - PRE_S, fault.t0)
}

// The faults of a run from its per-sample fault column: one { kind, t0, t1 } per stretch of the same fault
export function faultSpans(t, column) {
  const spans = []
  if (!t || !column) return spans
  for (let i = 0; i < t.length; i++) {
    const kind = column[i]
    const last = spans[spans.length - 1]
    if (kind && last && last.kind === kind && last.end === i - 1) { last.t1 = t[i]; last.end = i }
    else if (kind) spans.push({ kind, t0: t[i], t1: t[i], end: i })
  }
  return spans.map(({ end, ...span }) => span)
}

// rows: [{ kind, t0, t1, cells: [{ id, phys, twin }] }]; columns: [{ id, title, unit }]
export function ReactionTable({ rows, columns, caption = 'physical / twin free', onRow = null }) {
  return (
    <div className="reaction-table-wrap">
      <table className="reaction-table">
        <caption>
          Reaction per fault: mean of the last {POST_S} s of the fault minus the {PRE_S} s before it ({caption})
        </caption>
        <thead>
          <tr>
            <th>Fault</th>
            {columns.map((col) => <th key={col.id}>Δ {col.title.toLowerCase()} ({col.unit})</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={`${row.kind}${row.t0}`} onClick={onRow ? () => onRow(row) : undefined} className={onRow ? 'clickable' : ''}>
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
  )
}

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

export default function FailureReaction({ session, spec, cut, trimmed, cursor, follow, onSeek, onRangeChange, onZoom, header }) {
  const stackRef = useRef(null)
  useScale(stackRef)
  const { t, faults } = session

  // Charts declared in twin/charts (build_reaction_dashboard). The table compares, per chart, the first trace
  // with role "physical" against the first with role "twin", before smoothing.
  const panels = useMemo(() => buildPanels(spec, session.columns, { needData: true, t }).map((panel) => {
    const role = (name) => panel.series.find((item) => item.role === name)?.source
    return { ...panel, id: panel.title, phys: role('physical'), twin: role('twin') }
  }), [spec, session, t])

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
    <section className="playback-section reaction-section" data-section="Failure Reaction">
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
      <ReactionTable rows={table} columns={panels} onRow={(row) => span(row.t0, row.t1)} />
    </section>
  )
}
