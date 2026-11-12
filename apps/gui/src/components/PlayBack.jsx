import { useEffect, useMemo, useRef, useState } from 'react'
import LineChart from './LineChart.jsx'
import TemperatureHeatmap, { sessionStats } from './TemperatureHeatmap.jsx'
import RangeCutter from './RangeCutter.jsx'
import Experiments, { ExperimentLibrary } from './Experiments.jsx'
import CorrelationAnalysis, { hasCorrelation } from './CorrelationAnalysis.jsx'
import PlaybackTwin from './PlaybackTwin.jsx'
import { CHART_VIEWS, ViewSwitch } from './TwinCharts.jsx'
import FailureReaction, { REACTION_VIEW } from './FailureReaction.jsx'

const APP_VIEWS = CHART_VIEWS.filter((item) => item.id !== 'failure')
import DiameterGauge, { hasDiameter } from './DiameterGauge.jsx'
import { classifyDiameter, dimIntervals } from '../diameterFilters.js'
import { parseSessionCsv } from '../sessionCsv.js'
import { cloud, findExperiment, uploadExperiment } from '../experiments.js'

const PANES = [
  { id: 'app', label: 'App' },
  { id: 'twin', label: 'Digital Twin' },
  { id: 'teleop', label: 'Teleop' },
]

function formatDuration(seconds) {
  if (seconds >= 60) return `${(seconds / 60).toFixed(1)} min`
  return `${seconds.toFixed(0)} s`
}

function firstMarked(session) {
  for (let i = 0; i < session.t.length; i++) {
    if (Number.isFinite(session.filtered[i]) || Number.isFinite(session.raw[i])) return session.t[i]
  }
  return session.t[0]
}

function nearestIndex(times, time) {
  let lo = 0
  let hi = times.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (times[mid] < time) lo = mid + 1
    else hi = mid
  }
  if (lo >= times.length) return times.length - 1
  if (lo > 0 && Math.abs(times[lo - 1] - time) < Math.abs(times[lo] - time)) return lo - 1
  return lo
}

function playRate(span) {
  const wall = Math.min(16, Math.max(4, span / 40))
  return span / wall
}

function finiteSeries(items) {
  return items.filter((item) => item.values?.some(Number.isFinite))
}

const INK = '#1a1a1a'
const TWIN_COLOR = '#7b3fa0'
const TWIN_FREE = '#d08a00'

function viewSeries(view, real, twin) {
  if (view === 'twin') return twin
  if (view === 'compare') return [...real, ...twin]
  return real
}

function pairSeries(measured, command, name) {
  const hasMeasured = measured?.some(Number.isFinite)
  const hasCommand = command?.some(Number.isFinite)
  const items = []
  if (hasMeasured) items.push({ name, values: measured, color: '#1a1a1a' })
  else if (hasCommand) items.push({ name, values: command, color: '#1a1a1a' })
  if (hasMeasured && hasCommand) items.push({ name: 'setpoint', values: command, color: '#c8322b', dashed: true })
  return items
}

function spanLabel(values, digits, unit) {
  let lo = Infinity
  let hi = -Infinity
  let n = 0
  for (const value of values || []) {
    if (!Number.isFinite(value)) continue
    n += 1
    if (value < lo) lo = value
    if (value > hi) hi = value
  }
  if (!n) return null
  return `${lo.toFixed(digits)}–${hi.toFixed(digits)} ${unit}`
}


function formatReadout(value, kind) {
  if (value == null || (typeof value === 'number' && !Number.isFinite(value))) return '—'
  if (kind === 'bool') return value ? 'on' : 'off'
  if (kind === 'gain') return String(Number(value.toPrecision(4)))
  if (kind === 'temp') return value.toFixed(1)
  if (kind === 'pct' || kind === 'int') return value.toFixed(0)
  if (kind === 'rpm') return value.toFixed(1)
  if (kind === 'mm') return value.toFixed(3)
  if (kind === 'coef') return value.toFixed(4)
  return String(value)
}

function PointReadout({ readout, cursor }) {
  if (!readout?.length) return <div className="playback-shelf" />
  return (
    <div className="playback-shelf" aria-label="Variables at the selected point">
      {readout.map((field) => (
        <span key={field.column} className="playback-var">
          <span className="playback-var-name">{field.label}</span>
          <strong>{formatReadout(field.values[cursor], field.kind)}</strong>
          {field.unit ? <span className="playback-var-unit">{field.unit}</span> : null}
        </span>
      ))}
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

function SessionMark({ stored }) {
  const label = stored ? 'Saved in the database' : 'Local file'
  return (
    <span className="playback-session-mark" title={label} aria-label={label}>
      {stored ? (
        <svg viewBox="0 0 16 16" aria-hidden="true">
          <path d="M5.1 12.4h6.2a2.35 2.35 0 0 0 .35-4.68 3.15 3.15 0 0 0-6.05-.95 2.15 2.15 0 0 0-.5 5.63z" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
        </svg>
      ) : (
        <svg viewBox="0 0 16 16" aria-hidden="true">
          <path d="M4.2 1.8h5.1L12 4.6v9.6H4.2z" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
          <path d="M9.2 1.9V4.7H12" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
        </svg>
      )}
    </span>
  )
}

function SessionTitle({ value, onRename, stored, saving, onSave }) {
  const [draft, setDraft] = useState(value)
  const skipCommit = useRef(false)
  useEffect(() => { setDraft(value) }, [value])

  const commit = () => {
    if (skipCommit.current) {
      skipCommit.current = false
      setDraft(value)
      return
    }
    const next = draft.trim()
    if (!next || next === value) {
      setDraft(value)
      return
    }
    onRename(next)
  }

  const unchanged = draft.trim() === value
  const save = () => {
    const next = draft.trim()
    if (!next || saving) return
    if (next !== value) onRename(next)
    onSave(next)
  }

  return (
    <div className="playback-session">
      <SessionMark stored={stored} />
      <input
        className="playback-session-title"
        aria-label="Session name"
        title="Rename"
        value={draft}
        maxLength={200}
        spellCheck={false}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault()
            event.currentTarget.blur()
          } else if (event.key === 'Escape') {
            skipCommit.current = true
            setDraft(value)
            event.currentTarget.blur()
          }
        }}
      />
      {onSave && (
        <button
          type="button"
          className="playback-pill playback-save"
          onMouseDown={(event) => event.preventDefault()}
          onClick={save}
          disabled={saving || !draft.trim() || (stored && unchanged)}
        >
          {saving ? 'Saving…' : stored && unchanged ? 'Saved' : 'Save to Database'}
        </button>
      )}
    </div>
  )
}

function PracticeBoard({ session, stats, title, onRename, stored, saving, onSave }) {
  const lineRef = useRef(null)
  const drawRef = useRef(null)
  const feedRef = useRef(null)
  const [tempOpen, setTempOpen] = useState(true)
  const [actOpen, setActOpen] = useState(true)
  const [feedOpen, setFeedOpen] = useState(true)
  const [corrOpen, setCorrOpen] = useState(true)
  const chartH = usePlotHeight(lineRef, tempOpen)
  const drawH = usePlotHeight(drawRef, actOpen)
  const feedH = usePlotHeight(feedRef, feedOpen)
  const [cut, setCut] = useState(() => ({ t0: session.t[0], t1: session.t[session.t.length - 1] }))
  const [head, setHead] = useState(() => firstMarked(session))
  const [playing, setPlaying] = useState(false)
  const [follow, setFollow] = useState(false)
  const [gaugeSource, setGaugeSource] = useState(() => (session.diameter?.some(Number.isFinite) ? 'camera' : 'sensor'))
  const [diameterFilter, setDiameterFilter] = useState(null)
  const [view, setView] = useState('real')
  const tw = session.twin
  const views = useMemo(() => [
    ...(tw ? APP_VIEWS : APP_VIEWS.filter((item) => item.id === 'real')),
    ...(session.faults ? [REACTION_VIEW] : []),
  ], [tw, session.faults])
  const v = views.some((item) => item.id === view) ? view : 'real'
  const switcher = views.length > 1 ? <ViewSwitch view={v} onChange={setView} views={views} /> : null
  const headRef = useRef(head)
  const endRef = useRef(cut.t1)
  const rateRef = useRef(1)
  const playingRef = useRef(false)
  const series = useMemo(() => {
    const setpoint = { name: 'setpoint', values: session.setpoint, color: '#c8322b', dashed: true }
    const real = [
      ...(v === 'compare' ? [] : [{ name: 'raw', values: session.raw, color: '#c9c9cf' }]),
      { name: v === 'compare' ? 'filtered (device)' : 'filtered', values: session.filtered, color: INK },
    ]
    const twin = [{ name: 'twin', values: tw?.temperature, color: TWIN_COLOR }]
    const duty = v === 'twin'
      ? [{ name: 'heater duty (twin)', values: tw?.heaterDuty, color: '#0f6e56', axis: 'right' }]
      : [{ name: 'heater duty', values: session.duty, color: '#0f6e56', axis: 'right' }]
    return finiteSeries([...viewSeries(v, real, twin), setpoint, ...duty])
  }, [session, v, tw])
  const heatSession = useMemo(() => (
    v === 'twin' && tw?.temperature
      ? { ...session, filtered: tw.temperature, raw: tw.temperature, duty: tw.heaterDuty || session.duty }
      : session
  ), [session, v, tw])
  const diameterSeries = useMemo(() => {
    const hasCalibrator = session.diameterIg?.some(Number.isFinite)
    const real = [
      { name: hasCalibrator ? 'camera' : 'diameter', values: session.diameter, color: INK },
      ...(hasCalibrator ? [{ name: 'calibrator', values: session.diameterIg, color: '#3c3489', dashed: Boolean(tw) }] : []),
    ]
    const twin = [
      ...(v === 'twin' || !tw?.diameterSync ? [{ name: 'twin (inputs only)', values: tw?.diameter, color: TWIN_FREE }] : []),
      { name: 'twin (synced)', values: tw?.diameterSync, color: TWIN_COLOR },
    ]
    return finiteSeries([...viewSeries(v, real, twin), { name: 'setpoint', values: session.diameterSet, color: '#c8322b', dashed: true }])
  }, [session, v, tw])
  const actuatorSeries = useMemo(() => {
    const real = [{ name: v === 'compare' ? 'rpm (device)' : 'rpm', values: session.spooler, color: INK }]
    const twin = [{ name: v === 'compare' ? 'rpm (twin)' : 'rpm (twin)', values: tw?.spooler, color: TWIN_COLOR }]
    const duty = v === 'twin'
      ? [{ name: 'spooler duty (twin)', values: tw?.spoolerDuty, color: '#0f6e56', axis: 'right' }]
      : [{ name: 'spooler duty', values: session.spoolerDuty, color: '#0f6e56', axis: 'right' }]
    return finiteSeries([...viewSeries(v, real, twin), { name: 'setpoint', values: session.spoolerSet, color: '#c8322b', dashed: true }, ...duty])
  }, [session, v, tw])
  const extruderSeries = useMemo(() => pairSeries(session.extruder, session.extrusion, 'rpm'), [session])
  const fanSeries = useMemo(() => pairSeries(session.fan, session.fanCmd, 'duty'), [session])
  const drawing = diameterSeries.length > 0 || actuatorSeries.length > 0
  const feeding = extruderSeries.length > 0 || fanSeries.length > 0
  const correlating = hasCorrelation(session)
  const corr0 = nearestIndex(session.t, cut.t0)
  const corr1 = nearestIndex(session.t, cut.t1)
  const drawMeta = useMemo(() => {
    const hasCalibrator = session.diameterIg?.some(Number.isFinite)
    return [
      spanLabel(session.diameter, 2, hasCalibrator ? 'mm camera' : 'mm'),
      hasCalibrator ? spanLabel(session.diameterIg, 2, 'mm calibrator') : null,
      spanLabel(session.spooler, 0, 'rpm'),
    ].filter(Boolean)
  }, [session])
  const feedMeta = useMemo(() => [
    spanLabel(session.extruder?.some(Number.isFinite) ? session.extruder : session.extrusion, 2, 'rpm'),
    spanLabel(session.fan?.some(Number.isFinite) ? session.fan : session.fanCmd, 0, '% fan'),
  ].filter(Boolean), [session])
  const trimmed = cut.t0 > stats.t0 + 0.05 || cut.t1 < stats.t1 - 0.05
  const cursor = nearestIndex(session.t, head)
  const diameterMarks = useMemo(() => {
    const trace = gaugeSource === 'sensor' && session.diameterIg?.some(Number.isFinite) ? session.diameterIg : session.diameter
    return classifyDiameter(session.t, trace, session.diameterSet)
  }, [session, gaugeSource])
  const diameterDim = useMemo(() => (
    diameterFilter ? dimIntervals(session.t, diameterMarks[diameterFilter], diameterFilter) : null
  ), [session, diameterMarks, diameterFilter])

  useEffect(() => {
    playingRef.current = false
    setPlaying(false)
    setFollow(false)
    setCut({ t0: session.t[0], t1: session.t[session.t.length - 1] })
    const next = firstMarked(session)
    headRef.current = next
    setHead(next)
    setGaugeSource(session.diameter?.some(Number.isFinite) ? 'camera' : 'sensor')
    setDiameterFilter(null)
  }, [session])

  useEffect(() => {
    if (!playing) return undefined
    let last = performance.now()
    const timer = setInterval(() => {
      if (!playingRef.current) return
      const now = performance.now()
      const dt = (now - last) / 1000
      last = now
      const next = Math.min(endRef.current, headRef.current + dt * rateRef.current)
      headRef.current = next
      setHead(next)
      if (next >= endRef.current - 1e-3) {
        playingRef.current = false
        setPlaying(false)
        setFollow(false)
      }
    }, 50)
    return () => clearInterval(timer)
  }, [playing])

  const onCut = ({ start, end, head: nextHead }) => {
    playingRef.current = false
    setPlaying(false)
    setFollow(false)
    setCut({ t0: start, t1: end })
    headRef.current = nextHead
    setHead(nextHead)
  }

  const togglePlay = () => {
    if (playingRef.current) {
      playingRef.current = false
      setPlaying(false)
      return
    }
    const resume = follow && head > cut.t0 + 0.05 && head < cut.t1 - 0.05
    const start = resume ? head : cut.t0
    headRef.current = start
    endRef.current = cut.t1
    rateRef.current = playRate(Math.max(0.2, cut.t1 - cut.t0))
    setHead(start)
    setFollow(true)
    playingRef.current = true
    setPlaying(true)
  }

  const seek = (time) => {
    playingRef.current = false
    setPlaying(false)
    setFollow(false)
    const next = Math.min(Math.max(time, cut.t0), cut.t1)
    headRef.current = next
    setHead(next)
  }

  const selectDiameterFilter = (next) => {
    setDiameterFilter(next)
    if (!next) return
    const i = diameterMarks[next].indexOf(1)
    if (i >= 0) seek(session.t[i])
  }

  const zoomRange = (next) => {
    if (!next) onCut({ start: stats.t0, end: stats.t1, head })
    else onCut({ start: next.t0, end: next.t1, head: Math.min(Math.max(head, next.t0), next.t1) })
  }

  const wholeSession = () => {
    onCut({ start: stats.t0, end: stats.t1, head: Math.min(Math.max(head, stats.t0), stats.t1) })
  }

  return (
    <div className="playback-board">
      <div className="playback-body">
        {hasDiameter(session) && (
          <DiameterGauge
            session={session}
            cursor={cursor}
            onSeek={seek}
            source={gaugeSource}
            onSource={setGaugeSource}
            filter={diameterFilter}
            onFilter={selectDiameterFilter}
            marks={diameterMarks}
          />
        )}
        <div className="playback-main">
        <SessionTitle value={title} onRename={onRename} stored={stored} saving={saving} onSave={onSave} />
        <div className="playback-scroll">
        {v === 'reaction' ? (
          <FailureReaction
            session={session}
            cut={cut}
            trimmed={trimmed}
            cursor={cursor}
            follow={follow}
            onSeek={seek}
            onRangeChange={zoomRange}
            onZoom={(t0, t1) => onCut({ start: t0, end: t1, head: Math.min(Math.max(head, t0), t1) })}
            header={(
              <div className="playback-analysis-row">
                <span className="playback-analysis reaction-title">Failure Reaction</span>
                {switcher}
              </div>
            )}
          />
        ) : (
        <>
        <section className={`playback-section ${tempOpen ? '' : 'collapsed'}`}>
          <div className="playback-analysis-row">
            <SectionTitle open={tempOpen} onToggle={() => setTempOpen((value) => !value)}>Temperature Analysis</SectionTitle>
            {switcher}
          </div>
          {tempOpen && (
            <>
          <div className="playback-meta">
            <span>{formatDuration(stats.t1 - stats.t0)}</span>
            <span>{stats.cMin.toFixed(1)}–{stats.cMax.toFixed(1)} °C</span>
          </div>
          <div className="playback-row">
            <TemperatureHeatmap
            session={heatSession}
            range={cut}
            mark={head}
            reveal={follow}
            onSeek={seek}
            onRangeChange={zoomRange}
            dim={diameterDim}
          />
            <div className="playback-line" ref={lineRef}>
              <LineChart title="Temperature" unit="°C" unitRight="heater duty %" t={session.t} series={series} height={chartH} xRange={trimmed ? [cut.t0, cut.t1] : null} cursorIndex={cursor} reveal={follow} onSeek={seek} onRangeChange={zoomRange} dim={diameterDim} />
            </div>
          </div>
            </>
          )}
        </section>
        {drawing && (
          <section className={`playback-section playback-draw ${actOpen ? '' : 'collapsed'}`}>
            <SectionTitle open={actOpen} onToggle={() => setActOpen((value) => !value)}>Actuator Analysis</SectionTitle>
            {actOpen && (
              <>
            <div className="playback-meta">
              {drawMeta.map((label) => <span key={label}>{label}</span>)}
            </div>
            <div className="playback-row" ref={drawRef}>
              {diameterSeries.length > 0 && (
                <div className="playback-line">
                  <LineChart title="Diameter" unit="mm" t={session.t} series={diameterSeries} height={drawH} xRange={trimmed ? [cut.t0, cut.t1] : null} cursorIndex={cursor} reveal={follow} onSeek={seek} onRangeChange={zoomRange} dim={diameterDim} />
                </div>
              )}
              {actuatorSeries.length > 0 && (
                <div className="playback-line">
                  <LineChart title="Spooler" unit="rpm" unitRight="duty %" t={session.t} series={actuatorSeries} height={drawH} xRange={trimmed ? [cut.t0, cut.t1] : null} cursorIndex={cursor} reveal={follow} onSeek={seek} onRangeChange={zoomRange} dim={diameterDim} />
                </div>
              )}
            </div>
              </>
            )}
          </section>
        )}
        {feeding && (
          <section className={`playback-section playback-draw ${feedOpen ? '' : 'collapsed'}`}>
            <SectionTitle open={feedOpen} onToggle={() => setFeedOpen((value) => !value)}>Extrusion Analysis</SectionTitle>
            {feedOpen && (
              <>
            <div className="playback-meta">
              {feedMeta.map((label) => <span key={label}>{label}</span>)}
            </div>
            <div className="playback-row" ref={feedRef}>
              {extruderSeries.length > 0 && (
                <div className="playback-line">
                  <LineChart title="Extruder" unit="rpm" t={session.t} series={extruderSeries} height={feedH} xRange={trimmed ? [cut.t0, cut.t1] : null} cursorIndex={cursor} reveal={follow} onSeek={seek} onRangeChange={zoomRange} dim={diameterDim} />
                </div>
              )}
              {fanSeries.length > 0 && (
                <div className="playback-line">
                  <LineChart title="Fan" unit="%" t={session.t} series={fanSeries} height={feedH} xRange={trimmed ? [cut.t0, cut.t1] : null} cursorIndex={cursor} reveal={follow} onSeek={seek} onRangeChange={zoomRange} dim={diameterDim} />
                </div>
              )}
            </div>
              </>
            )}
          </section>
        )}
        {correlating && (
          <section className={`playback-section playback-correlation ${corrOpen ? '' : 'collapsed'}`}>
            <SectionTitle open={corrOpen} onToggle={() => setCorrOpen((value) => !value)}>Correlation Analysis</SectionTitle>
            {corrOpen && (
              <CorrelationAnalysis session={session} i0={Math.min(corr0, corr1)} i1={Math.max(corr0, corr1)} trimmed={trimmed} />
            )}
          </section>
        )}
        </>
        )}
        </div>
        </div>
      </div>
      <PointReadout readout={session.readout} cursor={cursor} />
      <footer className="playback-dock">
        <RangeCutter
          min={stats.t0}
          max={stats.t1}
          start={cut.t0}
          end={cut.t1}
          head={head}
          onChange={onCut}
          actions={(
            <div className="playback-dock-actions">
              <button type="button" className="playback-pill playback-play" onClick={togglePlay} aria-pressed={playing}>
                {playing ? (
                  <svg viewBox="0 0 10 10" aria-hidden="true"><path d="M1.6 1.2h2.2v7.6H1.6zm4.6 0h2.2v7.6H6.2z" /></svg>
                ) : (
                  <svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2.1 1.15v7.7L8.7 5z" /></svg>
                )}
                {playing ? 'Pause' : 'Play'}
              </button>
              <button type="button" className="playback-pill" onClick={wholeSession}>Whole session</button>
            </div>
          )}
        />
      </footer>
    </div>
  )
}

export default function PlayBack() {
  const [pane, setPane] = useState('app')
  const [session, setSession] = useState(null)
  const [source, setSource] = useState('')
  const [name, setName] = useState('')
  const [preset, setPreset] = useState(null)
  const [stored, setStored] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [over, setOver] = useState(false)

  const applyText = (text, fileName, nextPreset, fromCloud) => {
    setSession(parseSessionCsv(text))
    setSource(text)
    setName(fileName)
    setPreset(nextPreset)
    setStored(Boolean(fromCloud))
    setError('')
  }

  useEffect(() => {
    if (!source || stored) return undefined
    let cancel = false
    findExperiment(source)
      .then((row) => { if (!cancel && row) setStored(true) })
      .catch(() => {})
    return () => { cancel = true }
  }, [source, stored])

  const load = (file) => {
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => {
      try {
        const text = String(reader.result)
        applyText(text, file.name, { title: file.name.replace(/\.csv$/i, ''), note: '' })
      } catch (e) {
        setError(e.message)
      }
    }
    reader.onerror = () => setError('Could not read the file')
    reader.readAsText(file)
  }

  const onFile = (e) => {
    load(e.target.files?.[0])
    e.target.value = ''
  }

  const clearFile = () => {
    setSession(null)
    setSource('')
    setName('')
    setPreset(null)
    setStored(false)
    setError('')
    setPane((current) => (current === 'compare' ? 'twin' : current))
  }

  const openCloud = (text, fileName, nextPreset) => {
    try {
      applyText(text, fileName, nextPreset, true)
    } catch (e) {
      setError(e.message)
    }
  }

  const saveExperiment = async (experimentName) => {
    if (!source || !session || saving) return
    setSaving(true)
    setError('')
    try {
      await uploadExperiment({
        name: experimentName,
        notes: '',
        filename: name,
        text: source,
        durationS: session.t[session.t.length - 1] - session.t[0],
        sampleCount: session.t.length,
      })
      setStored(true)
    } catch (e) {
      setError(e.message)
    } finally {
      setSaving(false)
    }
  }

  const stats = session ? sessionStats(session) : null
  const compareReady = Boolean(session) && (pane === 'twin' || pane === 'compare')

  return (
    <div className="playback">
      <header className="playback-bar">
        <div className="playback-lead">
          <span className="sidebar-title">PlayBack</span>
        </div>
        <div className="playback-views" role="tablist" aria-label="Playback views">
          {PANES.map((item) => (
            item.id === 'twin' ? (
              <div key="twin" className={`playback-twin-switch ${compareReady ? 'open' : ''}`}>
                <button
                  type="button"
                  role="tab"
                  aria-selected={pane === 'twin'}
                  className={`playback-view ${pane === 'twin' ? 'active' : ''}`}
                  onClick={() => setPane('twin')}
                >
                  {item.label}
                </button>
                <div className="playback-compare-slot">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={pane === 'compare'}
                    aria-hidden={!compareReady}
                    tabIndex={compareReady ? 0 : -1}
                    className={`playback-view playback-compare ${pane === 'compare' ? 'active' : ''}`}
                    onClick={() => setPane('compare')}
                  >
                    Compare
                  </button>
                </div>
              </div>
            ) : (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={pane === item.id}
                className={`playback-view ${pane === item.id ? 'active' : ''}`}
                onClick={() => setPane(item.id)}
              >
                {item.label}
              </button>
            )
          ))}
        </div>
        <div className="playback-tools">
          <Experiments onOpen={openCloud} />
          {name ? (
            <div className="playback-chip" title={name}>
              <span className="playback-chip-name">{name}</span>
              <button type="button" className="playback-chip-x" aria-label="Remove CSV" onClick={clearFile}>
                <svg viewBox="0 0 12 12" aria-hidden="true">
                  <path d="M3 3l6 6M9 3L3 9" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
                </svg>
              </button>
            </div>
          ) : (
            <label className="playback-add" aria-label="Add Practice Data">
              <span className="playback-add-plus" aria-hidden="true">
                <svg viewBox="0 0 12 12">
                  <path d="M6 1.6v8.8M1.6 6h8.8" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
                </svg>
              </span>
              <span className="playback-add-label">Add Practice Data</span>
              <input type="file" accept=".csv,text/csv" onChange={onFile} />
            </label>
          )}
        </div>
      </header>
      <main
        className={`screen playback-stage ${over ? 'dragover' : ''}`}
        onDragEnter={(e) => { e.preventDefault(); setOver(true) }}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOver(false) }}
        onDrop={(e) => {
          e.preventDefault()
          setOver(false)
          load(e.dataTransfer.files?.[0])
        }}
      >
        {error && <p className="refresh-error">{error}</p>}
        {pane === 'app' && !session && (
          cloud ? <ExperimentLibrary onOpen={openCloud} /> : (
            <div className="playback-empty">
              <p>Open a session CSV to map temperature across the run.</p>
              <label className="playback-pill playback-open">
                Open CSV
                <input type="file" accept=".csv,text/csv" onChange={onFile} />
              </label>
            </div>
          )
        )}
        {pane === 'app' && session && stats && (
          <PracticeBoard
            session={session}
            stats={stats}
            title={preset?.title || name.replace(/\.csv$/i, '')}
            onRename={(next) => setPreset((current) => ({ title: next, note: current?.note || '' }))}
            stored={stored}
            saving={saving}
            onSave={cloud ? saveExperiment : null}
          />
        )}
        <div className="playback-twin-keep" hidden={pane !== 'twin'}>
          <PlaybackTwin />
        </div>
        {pane === 'compare' && <div className="playback-compare-stage" />}
        {pane === 'teleop' && <div className="playback-empty" />}
      </main>
    </div>
  )
}
