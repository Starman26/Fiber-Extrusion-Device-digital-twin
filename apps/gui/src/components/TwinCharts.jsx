import { useEffect, useMemo, useRef, useState } from 'react'
import { chartChanges } from '../chartChange.js'
import LineChart from './LineChart.jsx'
import { CodeIcon } from './CodeEditor.jsx'
import { buildPanels, inView, isShadowed, specProblem, withChanges } from '../chartSpec.js'
import defaultCharts from '../defaultCharts.json'
import { ReactionTable, change, faultSpans } from './FailureReaction.jsx'

export const CHART_VIEWS = [
  { id: 'twin', label: 'Twin' },
  { id: 'real', label: 'Physical Device' },
  { id: 'compare', label: 'Compare' },
  { id: 'failure', label: 'Failure' },
]
const VIEWS = CHART_VIEWS

const VIEW_ICONS = {
  // two overlapping copies
  twin: 'M2.5 2.5h8v8h-8zM5.5 10.5v3h8v-8h-3',
  // the machine on its feet
  real: 'M2.5 3.5h11v8h-11zM5 11.5v2M11 11.5v2M5 6.5h6M8 6.5v2',
  // two opposite arrows
  compare: 'M2.5 5.5h10.5M10.5 3 13 5.5 10.5 8M13.5 10.5H3M5.5 8 3 10.5 5.5 13',
  // warning triangle
  failure: 'M8 2.5 14 13H2zM8 6.5v3M8 11.2v.1',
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

// Dashboards declared in twin/charts (GET /api/twin/charts): { twin, playback, reaction }. One copy for the whole
// app: the one bundled with it is used until Python answers and when it fails; reloadCharts() after the file is edited.
const chartStore = { specs: defaultCharts, error: '', machine: null, listeners: new Set() }

export const chartSpecs = () => chartStore.specs

// A viewer of a shared session has no Python to ask: it draws the host's dashboards (sent with the run), else the built-in ones
export function fixCharts(specs) {
  chartStore.fixed = true
  if (specs && Object.keys(defaultCharts).every((name) => !specProblem(specs[name]))) chartStore.specs = specs
  chartStore.error = ''
  chartStore.listeners.forEach((listener) => listener())
}

export async function reloadCharts(machine = chartStore.machine || 'mit') {
  chartStore.machine = machine
  if (chartStore.fixed) return
  try {
    const response = await fetch(`/api/twin/charts?machine=${encodeURIComponent(machine)}`)
    const body = await response.json()
    if (!body?.ok) throw new Error(body?.error || `request failed (${response.status})`)
    for (const name of Object.keys(defaultCharts)) {
      const problem = specProblem(body.dashboards?.[name])
      if (problem) throw new Error(`${name}: ${problem}`)
    }
    if (chartStore.machine !== machine) return
    chartStore.specs = body.dashboards
    chartStore.error = ''
  } catch (e) {
    const missing = /No module named '?([\w.]+)/.exec(e.message)?.[1]
    chartStore.error = `Charts from twin/charts could not be loaded, showing the built-in ones: ${e.message}` +
      (missing ? `. The app's Python lacks ${missing}: run pip install -r requirements.txt in the repository (or its .venv) and restart the app.` : '')
  }
  chartStore.listeners.forEach((listener) => listener())
}

// machine: only the panel that picks the machine passes it
export function useChartSpec(machine) {
  const [, redraw] = useState(0)
  useEffect(() => {
    const listener = () => redraw((n) => n + 1)
    chartStore.listeners.add(listener)
    return () => { chartStore.listeners.delete(listener) }
  }, [])
  useEffect(() => {
    if (machine ? chartStore.machine !== machine : chartStore.machine === null) reloadCharts(machine)
  }, [machine])
  return { specs: chartStore.specs, spec: chartStore.specs.twin, error: chartStore.error, reload: reloadCharts }
}

// The one "Code editor" button of every view (the map's own, inside its iframe, copies this look: .code-toggle)
export function CodeButton({ open, onClick, title = 'Add, remove or change the charts of this panel' }) {
  return (
    <button type="button" className={`code-toggle chart-code-button${open ? ' on' : ''}`} onClick={onClick} aria-pressed={open} title={title}>
      <CodeIcon /> Code editor
    </button>
  )
}

export function useTwinCharts(data, spec = defaultCharts.twin) {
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
  const shadowed = isShadowed(S)
  const panels = useMemo(() => (data ? buildPanels(spec, withChanges(S), { onTarget }) : []), [data, spec, onTarget])  // eslint-disable-line react-hooks/exhaustive-deps

  return { t, idx, setIdx, jumpTo, onTarget, setOnTarget, panels, shadowed, spec, series: S }
}

// Columns of the Failure view's table: the run (or the FrED) against its healthy copy (or its twin)
const REACTION_COLUMNS = [
  { id: 'heater_duty_pct', title: 'Heater duty', unit: '%' },
  { id: 'temperature_filtered_C', title: 'Temperature reading', unit: '°C' },
  { id: 'spooler_duty_pct', title: 'Spool duty', unit: '%' },
  { id: 'spooler_rpm', title: 'Spool rpm (measured)', unit: 'rpm' },
  { id: 'diameter_mm', title: 'Diameter', unit: 'mm' },
]

function FailureTable({ t, series, shadowed, onRow }) {
  const reference = (name) => series[shadowed ? (name === 'diameter_mm' ? 'fiber_diameter_mm_twin' : `${name}_twin`) : `${name}_healthy`]
  const columns = REACTION_COLUMNS.filter((col) => series[col.id] && reference(col.id))
  const rows = useMemo(() => faultSpans(t, series.fault).map((f) => ({
    ...f,
    cells: columns.map((col) => ({ id: col.id, phys: change(t, series[col.id], f), twin: change(t, reference(col.id), f) })),
  })), [t, series, shadowed])  // eslint-disable-line react-hooks/exhaustive-deps
  if (!rows.length || !columns.length) return null
  return (
    <section className="playback-section failure-reaction-table">
      <ReactionTable rows={rows} columns={columns} caption={shadowed ? 'physical / twin' : 'with failure / without failure'} onRow={onRow} />
    </section>
  )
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
        {VIEW_ICONS[current.id] && (
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d={VIEW_ICONS[current.id]} fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )}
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

export function usePlotHeight(ref, active) {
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
    <figure className="chart" data-chart={title}>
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
        tools={setOnTarget && panel.series.some((item) => item.near) ? (
          <button type="button" className={`replay-pill ${onTarget ? 'active' : ''}`} title="Only the samples close to the target" onClick={() => setOnTarget((v) => !v)}>
            On target
          </button>
        ) : null}
      />
    )
  }
  return slot ? <Slot title={slot[0]} unit={slot[1]} /> : null
}

// A row declared without charts: the skeleton a new project starts from (dtm new). Charts are added in its code.
export function ChartsWanted({ file }) {
  return (
    <div className="charts-wanted">
      <span>No charts in this row yet. Add one with <b className="code-mention"><CodeIcon /> Code editor</b> ({file}): a <code>Chart</code> with its <code>Trace</code>s, then save.</span>
    </div>
  )
}

// While a failure is on, a chart that changed since it started is tinted red, stronger the more it changed (chartChange.js)
const changeMark = (amount) => (amount ? { className: ' fault-change', style: { '--fault-change': amount.toFixed(2) } } : { className: '', style: undefined })

function Section({ title, open, onToggle, extra = null, draw = false, change = 0, children }) {
  const mark = changeMark(change)
  return (
    <section className={`playback-section${draw ? ' playback-draw' : ''}${open ? '' : ' collapsed'}${mark.className}`} style={mark.style} data-section={title}>
      <div className="playback-analysis-row">
        <SectionTitle open={open} onToggle={onToggle}>{title}</SectionTitle>
        {extra}
      </div>
      {open && children}
    </section>
  )
}

// One row of the dashboard. A lone chart that the panel replaces by its own plot in some views (the heat map) takes
// the full width; the others share a row.
function ChartSection({ section, shown, view, empty, plot, extra, r, viewRange, changes = {} }) {
  const { t, idx, jumpTo, onTarget, setOnTarget } = r
  const [open, setOpen] = useState(true)
  const ref = useRef(null)
  const wide = section.charts.length === 1 && Object.keys(section.charts[0].replace || {}).length > 0
  const replaced = wide && section.charts[0].replace[view]
  const height = usePlotHeight(ref, open && !replaced)
  // a row with nothing to compare (extrusion and fan) is left out of the Failure view
  if (view === 'failure' && !empty && !section.charts.some((chart) => shown[chart.title])) return null
  const panel = (chart) => (
    <ChartPanel panel={shown[chart.title]} slot={empty ? [chart.title, chart.unit] : null} t={t} viewRange={viewRange} idx={idx}
      height={height} onTarget={onTarget} setOnTarget={setOnTarget} onSeek={jumpTo} />
  )
  const blank = <div className="heat"><div className="heat-plot twin-slot-plot" /></div>
  let body
  if (!section.charts.length) body = <ChartsWanted file="twin/charts/twin_panel.py" />
  else if (replaced) body = plot || blank
  else if (wide) body = shown[section.charts[0].title] ? <div className="playback-line" ref={ref}>{panel(section.charts[0])}</div> : blank
  else {
    body = (
      <div className="playback-row" ref={ref}>
        {section.charts.map((chart) => {
          if (!(shown[chart.title] || empty)) return null
          const mark = changeMark(changes[chart.title])
          return <div className={`playback-line${mark.className}`} style={mark.style} key={chart.title}>{panel(chart)}</div>
        })}
      </div>
    )
  }
  return (
    <Section title={section.title} open={open} onToggle={() => setOpen((value) => !value)} extra={extra} draw={!wide}
      change={wide ? changes[section.charts[0].title] : 0}>
      {body}
    </Section>
  )
}

export default function TwinCharts({ r, viewRange, heatPlot = null, twinHeatPlot = null, view: picked = 'twin', onView, hideSwitch = false, onCode = null, codeOpen = false, notice = '', faultSince = null }) {
  const { panels, shadowed, spec } = r
  // a project whose charts declare no Failure view shows its Compare charts there
  const view = picked === 'failure' && !spec?.views?.some((item) => item.id === 'failure') ? 'compare' : picked
  const setView = onView || (() => {})
  const shown = useMemo(() => Object.fromEntries(panels.map((panel) => {
    const series = inView(panel.series, view)
    return series.length ? [panel.title, { ...panel, series }] : null
  }).filter(Boolean)), [panels, view])
  const empty = panels.length === 0
  const changes = useMemo(() => chartChanges(r.t, shown, faultSince), [r.t, shown, faultSince])
  const tempPlot = view === 'twin'
    ? (twinHeatPlot || (shadowed ? null : heatPlot))
    : view === 'real'
      ? (shadowed ? heatPlot : null)
      : null
  const tools = (
    <>
      {onCode && <CodeButton open={codeOpen} onClick={onCode} />}
      {hideSwitch ? null : <ViewSwitch view={picked} onChange={setView} />}
    </>
  )

  return (
    <div className="playback-scroll" data-board="twin">
      {notice && <p className="refresh-error">{notice}</p>}
      {view === 'failure' && shadowed && (
        <p className="chart-hint">FrED minus its digital twin. Near 0, the machine does what the twin predicts.</p>
      )}
      {(spec?.sections || []).map((section, i) => (
        <ChartSection key={section.title} section={section} shown={shown} view={view} empty={empty} plot={tempPlot}
          extra={i === 0 ? tools : null} r={r} viewRange={viewRange} changes={changes} />
      ))}
      {picked === 'failure' && r.series && (
        <FailureTable t={r.t} series={r.series} shadowed={shadowed} onRow={(row) => r.jumpTo(row.t0)} />
      )}
    </div>
  )
}
