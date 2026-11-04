import { useEffect, useMemo, useState } from 'react'
import LineChart from './LineChart.jsx'

const BLUE = '#1f5fbf'
const RED = '#c8322b'
const GREEN = '#0f6e56'
const PURPLE = '#7b3fa0'
const CYAN = '#0e8a9c'
const AMBER = '#d08a00'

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

const pick = (series, ...names) => names.find((n) => series[n]) ?? null

export function useTwinCharts(data) {
  const [idx, setIdx] = useState(0)
  const [onTarget, setOnTarget] = useState(false)

  const n = data?.t.length ?? 0
  const t = data?.t
  const S = data?.series ?? {}

  // Live updates share data.id, so the cursor survives each refresh.
  const dataKey = data?.id ?? data
  useEffect(() => { setIdx(0) }, [dataKey])

  const jumpTo = (time) => setIdx(Math.min(n - 1, lowerBound(t, time)))

  const panels = useMemo(() => {
    if (!data) return []
    const out = []
    const temp = pick(S, 'temperature_filtered_C', 'measured_temperature')
    const raw = pick(S, 'temperature_raw_C', 'temperature_raw')
    const truth = pick(S, 'hot_end_temperature_C')
    const tsp = pick(S, 'target_temperature_C', 'temperature_setpoint')
    const hd = pick(S, 'heater_duty_pct', 'heater_duty')
    if (temp) out.push({ title: 'Temperature', unit: '°C', unitRight: 'heater duty %', series: [
      raw && { name: 'raw', values: S[raw], color: '#c9c9cf' },
      truth && { name: 'hot-end (true)', values: S[truth], color: '#c9c9cf' },
      { name: 'T filtered', values: S[temp], color: '#1a1a1a' },
      tsp && { name: 'setpoint', values: S[tsp], color: RED, dashed: true },
      hd && { name: 'heater duty', values: S[hd], color: GREEN, axis: 'right' },
    ].filter(Boolean) })
    const rpm = pick(S, 'spooler_rpm', 'measured_rpm')
    const rol = pick(S, 'spooler_rpm_open_loop')
    const rsp = pick(S, 'motor_setpoint_rpm', 'rpm_setpoint')
    const md = pick(S, 'spooler_duty_pct', 'motor_duty')
    if (rpm || rol) out.push({ title: 'DC Spooling Motor', unit: 'rpm', unitRight: 'motor duty %', series: [
      rpm && { name: 'spooler rpm', values: S[rpm], color: BLUE },
      rol && { name: 'open loop rpm', values: S[rol], color: PURPLE },
      rsp && { name: 'setpoint', values: S[rsp], color: RED, dashed: true },
      md && { name: 'duty', values: S[md], color: GREEN, axis: 'right' },
    ].filter(Boolean) })
    const feed = pick(S, 'extrusion_motor_rpm', 'feed_rpm')
    const fan = pick(S, 'fan_duty_pct', 'fan_duty')
    if (feed || fan) out.push({ title: 'Extrusion and fan', unit: 'rpm', unitRight: 'fan duty %', series: [
      feed && { name: 'extrusion rpm', values: S[feed], color: '#b5179e' },
      fan && { name: 'fan', values: S[fan], color: CYAN, axis: 'right' },
    ].filter(Boolean) })
    const dia = pick(S, 'diameter_mm', 'measured_diameter')
    const dtrue = pick(S, 'fiber_diameter_mm')
    const dsp = pick(S, 'target_diameter_mm', 'diameter_setpoint')
    if (dia) {
      // Plot only fresh camera samples: where the sample counter (or the value) changes.
      const src = S[dia]
      const cnt = S.n_diameter
      const samples = src.map((v, i) => {
        if (!Number.isFinite(v)) return null
        const fresh = cnt ? (i === 0 || cnt[i] !== cnt[i - 1]) : (i === 0 || v !== src[i - 1])
        if (!fresh) return null
        if (onTarget && dsp) {
          const target = S[dsp][i]
          if (!Number.isFinite(target) || Math.abs(v - target) > 0.05) return null
        }
        return v
      })
      out.push({ title: 'Diameter', unit: 'mm', series: [
        dtrue && { name: 'fiber (true)', values: S[dtrue], color: '#c9c9cf' },
        { name: 'camera samples', values: samples, color: BLUE, kind: 'points' },
        dsp && { name: 'target', values: S[dsp], color: RED, dashed: true },
      ].filter(Boolean) })
    }
    return out
  }, [data, onTarget])  // eslint-disable-line react-hooks/exhaustive-deps

  return { t, idx, setIdx, jumpTo, onTarget, setOnTarget, panels }
}

export default function TwinCharts({ r, viewRange, lead = null, skipTitles = [] }) {
  const { t, idx, onTarget, setOnTarget, panels } = r
  return (
    <div className="screen sim-screen replay-main">
      <div className="replay-body">
        {lead}
        <div className="chart-grid">
          {panels.filter((p) => !skipTitles.includes(p.title)).map((p) => (
            <LineChart key={p.title} title={p.title} unit={p.unit} unitRight={p.unitRight} t={t} series={p.series} xRange={viewRange} cursorIndex={idx} height={250}
              tools={p.title === 'Diameter' ? (
                <button type="button" className={`replay-pill ${onTarget ? 'active' : ''}`} title="Camera samples within 0.05 mm of the target" onClick={() => setOnTarget((v) => !v)}>
                  On target
                </button>
              ) : null}
            />
          ))}
        </div>
      </div>
    </div>
  )
}
