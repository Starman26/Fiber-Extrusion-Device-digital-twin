import { useEffect, useMemo, useRef, useState } from 'react'
import LineChart from './LineChart.jsx'

const BLUE = '#1f5fbf'
const RED = '#c8322b'
const GREEN = '#0f6e56'
const PURPLE = '#7b3fa0'
const CYAN = '#0e8a9c'
const AMBER = '#d08a00'
const INK = '#1a1a1a'
const TWIN = '#7b3fa0'

export const CHART_VIEWS = [
  { id: 'twin', label: 'Twin' },
  { id: 'real', label: 'Physical Device' },
  { id: 'compare', label: 'Compare' },
  { id: 'failure', label: 'Failure' }, // same charts as Compare
]
const VIEWS = CHART_VIEWS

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

const trace = (name, values, color, extra = {}) => (values ? { name, values, color, ...extra } : null)

function inView(series, view) {
  return (series || []).filter((item) => !item.views || item.views.includes(view))
}

export function useTwinCharts(data) {
  const [idx, setIdx] = useState(0)
  const [onTarget, setOnTarget] = useState(false)

  const n = data?.t.length ?? 0
  const t = data?.t
  const S = data?.series ?? {}

  // Keyed on data.id so live refreshes keep the cursor
  const dataKey = data?.id ?? data
  useEffect(() => {
    const count = data?.t?.length ?? 0
    setIdx(data?.live && count ? count - 1 : 0)
  }, [dataKey])

  const jumpTo = (time) => setIdx(Math.min(n - 1, lowerBound(t, time)))
  const shadowed = Boolean(pick(S, 'temperature_filtered_C_twin', 'spooler_rpm_twin', 'fiber_diameter_mm_twin', 'fiber_diameter_mm_sync'))

  const panels = useMemo(() => {
    if (!data) return []
    const out = []
    const temp = pick(S, 'temperature_filtered_C', 'measured_temperature')
    const raw = pick(S, 'temperature_raw_C', 'temperature_raw')
    const truth = pick(S, 'hot_end_temperature_C')
    const tsp = pick(S, 'target_temperature_C', 'temperature_setpoint')
    const hd = pick(S, 'heater_duty_pct', 'heater_duty')
    const tTwin = pick(S, 'temperature_filtered_C_twin')
    const tDutyTwin = pick(S, 'heater_duty_pct_twin')
    const realTemp = shadowed ? ['real', 'compare'] : ['twin', 'compare']
    const twinTemp = shadowed ? ['twin', 'compare'] : ['twin']
    if (temp || tTwin) {
      out.push({ title: 'Temperature', unit: '°C', unitRight: 'heater duty %', series: [
        trace('raw', raw && S[raw], '#c9c9cf', { views: ['real'] }),
        trace('hot-end (true)', truth && S[truth], '#c9c9cf', { views: ['real'] }),
        trace('T filtered', temp && S[temp], INK, { views: realTemp }),
        trace('twin', tTwin && S[tTwin], TWIN, { views: twinTemp }),
        trace('setpoint', tsp && S[tsp], RED, { dashed: true, views: ['twin', 'real', 'compare'] }),
        trace('heater duty', hd && S[hd], GREEN, { axis: 'right', views: shadowed ? ['real'] : ['twin'] }),
        trace('twin duty', tDutyTwin && S[tDutyTwin], GREEN, { axis: 'right', views: ['twin'] }),
      ].filter(Boolean) })
    }
    const rpm = pick(S, 'spooler_rpm', 'measured_rpm')
    const rol = pick(S, 'spooler_rpm_open_loop')
    const rsp = pick(S, 'motor_setpoint_rpm', 'rpm_setpoint')
    const md = pick(S, 'spooler_duty_pct', 'motor_duty')
    const rpmTwin = pick(S, 'spooler_rpm_twin')
    const realRpm = shadowed ? ['real', 'compare'] : ['twin', 'compare']
    if (rpm || rol || rpmTwin) {
      out.push({ title: 'DC Spooling Motor', unit: 'rpm', unitRight: 'motor duty %', series: [
        trace('spooler rpm', rpm && S[rpm], BLUE, { views: realRpm }),
        trace('twin', rpmTwin && S[rpmTwin], TWIN, { views: ['twin', 'compare'] }),
        trace('open loop rpm', rol && S[rol], PURPLE, { views: ['real'] }),
        trace('setpoint', rsp && S[rsp], RED, { dashed: true, views: ['twin', 'real', 'compare'] }),
        trace('duty', md && S[md], GREEN, { axis: 'right', views: shadowed ? ['real'] : ['twin'] }),
      ].filter(Boolean) })
    }
    const feed = pick(S, 'extrusion_motor_rpm', 'feed_rpm')
    const fan = pick(S, 'fan_duty_pct', 'fan_duty')
    if (feed || fan) {
      out.push({ title: 'Extrusion and fan', unit: 'rpm', unitRight: 'fan duty %', series: [
        trace('extrusion rpm', feed && S[feed], '#b5179e', { views: ['twin', 'real', 'compare'] }),
        trace('fan', fan && S[fan], CYAN, { axis: 'right', views: ['twin', 'real', 'compare'] }),
      ].filter(Boolean) })
    }
    const dia = pick(S, 'diameter_mm', 'measured_diameter')
    const dtrue = pick(S, 'fiber_diameter_mm')
    const dsp = pick(S, 'target_diameter_mm', 'diameter_setpoint')
    const free = pick(S, 'fiber_diameter_mm_twin')
    const synced = pick(S, 'fiber_diameter_mm_sync')
    if (dia || free || synced || S.ig_mm_mean_window) {
      const src = dia ? S[dia] : null
      const cnt = S.n_diameter
      const samples = src ? src.map((v, i) => {
        if (!Number.isFinite(v)) return null
        const fresh = cnt ? (i === 0 || cnt[i] !== cnt[i - 1]) : (i === 0 || v !== src[i - 1])
        if (!fresh) return null
        if (onTarget && dsp) {
          const target = S[dsp][i]
          if (!Number.isFinite(target) || Math.abs(v - target) > 0.05) return null
        }
        return v
      }) : null
      const camLine = src ? src.map((v) => (Number.isFinite(v) && v > 0.05 ? v : null)) : null
      const igAll = S.ig_mm_mean_window ? S.ig_mm_mean_window.map((v) => (Number.isFinite(v) && v > 0.1 ? v : null)) : null
      const ig = igAll && igAll.some((v) => v !== null) ? igAll : null
      out.push({ title: 'Diameter', unit: 'mm', series: [
        trace('fiber (true)', dtrue && S[dtrue], '#c9c9cf', { views: ['real'] }),
        trace('camera', camLine, INK, { views: ['real', 'compare'] }),
        trace('IG-028 (extra)', ig, '#0e8a9c', { dashed: true, views: ['real', 'compare'] }),
        trace('twin (inputs only)', free && S[free], AMBER, { views: synced ? ['twin'] : ['twin', 'compare'] }),
        trace('twin (synced to camera)', synced && S[synced], TWIN, { views: ['twin', 'compare'] }),
        trace('camera samples', samples, BLUE, { kind: 'points', views: ['real'] }),
        trace('target', dsp && S[dsp], RED, { dashed: true, views: ['twin', 'real', 'compare'] }),
      ].filter(Boolean) })
    }
    return out
  }, [data, onTarget, shadowed])  // eslint-disable-line react-hooks/exhaustive-deps

  return { t, idx, setIdx, jumpTo, onTarget, setOnTarget, panels, shadowed }
}

function SectionTitle({ open, onToggle, children }) {
  return (
    <button type="button" className="playback-analysis" aria-expanded={open} onClick={onToggle}>
      <svg className={`group-chevron ${open ? 'open' : ''}`} viewBox="0 0 16 16" aria-hidden="true">
        <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {children}
    </button>
  )
}

export function ViewSwitch({ view, onChange, views = VIEWS }) {
  const i = Math.max(0, views.findIndex((item) => item.id === view))
  const current = views[i]
  const go = (step) => onChange(views[(i + step + views.length) % views.length].id)
  return (
    <div className="twin-view-switch" role="group" aria-label="Chart source">
      <button type="button" className="twin-view-chevron" aria-label="Previous chart view" onClick={() => go(-1)}>
        <svg className="group-chevron prev" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      <button type="button" className="twin-view-label" onClick={() => go(1)} aria-label={`Chart view ${current.label}. Next view`}>
        {current.label}
      </button>
      <button type="button" className="twin-view-chevron" aria-label="Next chart view" onClick={() => go(1)}>
        <svg className="group-chevron" viewBox="0 0 16 16" aria-hidden="true">
          <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
    </div>
  )
}

function usePlotHeight(ref, active) {
  const [height, setHeight] = useState(220)
  useEffect(() => {
    if (!active) return undefined
    const el = ref.current
    if (!el) return undefined
    const measure = () => {
      const plot = el.querySelector('.chart-plot')
      if (!plot) return
      const width = plot.clientWidth || 640
      const plotH = plot.clientHeight || 0
      el.style.setProperty('--plot-scale', String(width / 640))
      if (plotH < 80) return
      const next = Math.max(120, Math.round((640 * plotH) / width))
      setHeight((current) => (current === next ? current : next))
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    const plot = el.querySelector('.chart-plot')
    if (plot) observer.observe(plot)
    return () => observer.disconnect()
  }, [ref, active])
  return height
}

function Slot({ title, unit }) {
  return (
    <figure className="chart">
      <figcaption className="chart-head">
        <span className="chart-title">{title}{unit ? <span className="chart-unit"> ({unit})</span> : null}</span>
      </figcaption>
      <div className="chart-plot twin-slot-plot" />
    </figure>
  )
}

function ChartPanel({ panel, slot, t, viewRange, idx, height, onTarget, setOnTarget, onSeek }) {
  if (panel) {
    const hasRight = panel.series.some((item) => item.axis === 'right')
    return (
      <LineChart
        title={panel.title}
        unit={panel.unit}
        unitRight={hasRight ? panel.unitRight : ''}
        t={t}
        series={panel.series}
        xRange={viewRange}
        cursorIndex={idx}
        height={height}
        onSeek={onSeek}
        tools={panel.title === 'Diameter' && panel.series.some((item) => item.name === 'camera samples') ? (
          <button type="button" className={`replay-pill ${onTarget ? 'active' : ''}`} title="Camera samples within 0.05 mm of the target" onClick={() => setOnTarget((v) => !v)}>
            On target
          </button>
        ) : null}
      />
    )
  }
  return slot ? <Slot title={slot[0]} unit={slot[1]} /> : null
}

function Section({ title, open, onToggle, extra = null, draw = false, children }) {
  return (
    <section className={`playback-section${draw ? ' playback-draw' : ''}${open ? '' : ' collapsed'}`}>
      <div className="playback-analysis-row">
        <SectionTitle open={open} onToggle={onToggle}>{title}</SectionTitle>
        {extra}
      </div>
      {open && children}
    </section>
  )
}

export default function TwinCharts({ r, viewRange, heatPlot = null, twinHeatPlot = null, view: picked = 'twin', onView }) {
  const view = picked === 'failure' ? 'compare' : picked
  const { t, idx, jumpTo, onTarget, setOnTarget, panels, shadowed } = r
  const setView = onView || (() => {})
  const [tempOpen, setTempOpen] = useState(true)
  const [actOpen, setActOpen] = useState(true)
  const [feedOpen, setFeedOpen] = useState(true)
  const actRef = useRef(null)
  const feedRef = useRef(null)
  const tempRef = useRef(null)
  const shown = useMemo(() => panels.map((panel) => {
    const series = inView(panel.series, view)
    return series.length ? { ...panel, series } : null
  }), [panels, view])
  const byTitle = Object.fromEntries(shown.filter(Boolean).map((panel) => [panel.title, panel]))
  const spooler = byTitle['DC Spooling Motor']
  const extrusion = byTitle['Extrusion and fan']
  const diameter = byTitle.Diameter
  const temperature = byTitle.Temperature
  const empty = panels.length === 0
  const compareTemp = view === 'compare'
  const tempPlot = view === 'twin'
    ? (twinHeatPlot || (shadowed ? null : heatPlot))
    : view === 'real'
      ? (shadowed ? heatPlot : null)
      : null
  const actH = usePlotHeight(actRef, actOpen)
  const feedH = usePlotHeight(feedRef, feedOpen)
  const tempH = usePlotHeight(tempRef, tempOpen && compareTemp)
  const chart = (panel, height, slot) => (
    (panel || (empty && slot)) ? (
      <div className="playback-line">
        <ChartPanel panel={panel} slot={slot} t={t} viewRange={viewRange} idx={idx} height={height} onTarget={onTarget} setOnTarget={setOnTarget} onSeek={jumpTo} />
      </div>
    ) : null
  )

  return (
    <div className="playback-scroll">
      <Section
        title="Temperature Analysis"
        open={tempOpen}
        onToggle={() => setTempOpen((value) => !value)}
        extra={<ViewSwitch view={picked} onChange={setView} />}
      >
        {compareTemp ? (
          temperature ? (
            <div className="playback-line" ref={tempRef}>
              <ChartPanel panel={temperature} t={t} viewRange={viewRange} idx={idx} height={tempH} onSeek={jumpTo} />
            </div>
          ) : (
            <div className="heat"><div className="heat-plot twin-slot-plot" /></div>
          )
        ) : (
          tempPlot || (
            <div className="heat">
              <div className="heat-plot twin-slot-plot" />
            </div>
          )
        )}
      </Section>
      <Section title="Actuator Analysis" open={actOpen} onToggle={() => setActOpen((value) => !value)} draw>
        <div className="playback-row" ref={actRef}>
          {chart(diameter, actH, ['Diameter', 'mm'])}
          {chart(spooler, actH, ['DC Spooling Motor', 'rpm'])}
        </div>
      </Section>
      <Section title="Extrusion Analysis" open={feedOpen} onToggle={() => setFeedOpen((value) => !value)} draw>
        <div className="playback-row" ref={feedRef}>
          {chart(extrusion, feedH, ['Extrusion and fan', 'rpm'])}
        </div>
      </Section>
    </div>
  )
}
