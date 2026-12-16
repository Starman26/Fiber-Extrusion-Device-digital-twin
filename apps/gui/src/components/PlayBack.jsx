import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import LineChart from './LineChart.jsx'
import TemperatureHeatmap, { sessionStats } from './TemperatureHeatmap.jsx'
import RangeCutter from './RangeCutter.jsx'
import Experiments, { ExperimentLibrary } from './Experiments.jsx'
import CorrelationAnalysis, { hasCorrelation } from './CorrelationAnalysis.jsx'
import PlaybackTwin from './PlaybackTwin.jsx'
import TwinMap from './TwinMap.jsx'
import { CHART_VIEWS, ChartsWanted, CodeButton, useChartSpec, usePlotHeight } from './TwinCharts.jsx'
import CodeEditor, { CodeDrawer } from './CodeEditor.jsx'
import ChartFocus from './ChartFocus.jsx'
import { buildPanels, inView } from '../chartSpec.js'
import FailureReaction, { REACTION_VIEW } from './FailureReaction.jsx'
import AiView from './AiView.jsx'
import SettingsView from './SettingsView.jsx'
import { RunTwinBadge } from './TwinVersion.jsx'
import OrionSignIn from './OrionSignIn.jsx'
import ShareButton from './ShareButton.jsx'
import GameFrame from './GameFrame.jsx'

const APP_VIEWS = CHART_VIEWS.filter((item) => item.id !== 'failure')
import DiameterGauge, { hasDiameter } from './DiameterGauge.jsx'
import { classifyDiameter, dimIntervals } from '../diameterFilters.js'
import { parseSessionCsv } from '../sessionCsv.js'
import { cloud, findExperiment, uploadExperiment } from '../experiments.js'

const TWIN_TABS = [
  { id: 'figure', label: 'Figure' },
  { id: 'real', label: 'Physical Device' },
  { id: 'twin', label: 'Digital Twin' },
  { id: 'failure', label: 'Failure' },
  { id: 'webcam', label: 'Webcam' },
  { id: 'compare', label: 'Compare' },
]

const PANES = [
  { id: 'app', label: 'App' },
  { id: 'twin', label: 'Digital Twin' },
  { id: 'modelation', label: 'Modelation' },
  { id: 'ai', label: 'AI' },
  { id: 'settings', label: 'Settings' },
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

const READOUT_KEY = 'playback-variables'

function PointReadout({ readout, cursor }) {
  const [shown, setShown] = useState(() => {
    try { return localStorage.getItem(READOUT_KEY) !== 'hidden' } catch { return true }
  })
  if (!readout?.length) return <div className="playback-shelf" />
  const toggle = () => {
    setShown(!shown)
    try { localStorage.setItem(READOUT_KEY, shown ? 'hidden' : 'shown') } catch { /* private mode */ }
  }
  const label = shown ? 'Hide variables' : 'Show variables'
  return (
    <div className={`playback-shelf-row${shown ? '' : ' off'}`}>
      <button type="button" className="playback-shelf-eye" onClick={toggle} aria-pressed={shown} aria-label={label} title={label}>
        <svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M1.5 8S3.8 3.8 8 3.8 14.5 8 14.5 8 12.2 12.2 8 12.2 1.5 8 1.5 8z" />
          <circle cx="8" cy="8" r="2" />
          {shown ? null : <path d="M2.5 13.5 13.5 2.5" />}
        </svg>
      </button>
      {shown ? (
        <div className="playback-shelf" aria-label="Variables at the selected point">
          {readout.map((field) => (
            <span key={field.column} className="playback-var">
              <span className="playback-var-name">{field.label}</span>
              <strong>{formatReadout(field.values[cursor], field.kind)}</strong>
              {field.unit ? <span className="playback-var-unit">{field.unit}</span> : null}
            </span>
          ))}
        </div>
      ) : <span className="playback-shelf-hint">Variables hidden</span>}
    </div>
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

function SessionTitle({ value, onRename, stored, saving, onSave, actions = null, badge = null, middle = null }) {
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
      {badge}
      {middle}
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
      {actions}
    </div>
  )
}

// One row of the session dashboard: the charts of a section that have data in this view, each next to its companion
// plot (the heat map). The first section is always shown; the others only with something to draw.
function BoardSection({ section, shown, meta, extra, companions, chartProps }) {
  const [open, setOpen] = useState(true)
  const ref = useRef(null)
  const height = usePlotHeight(ref, open)
  const charts = section.charts.filter((chart) => shown[chart.title])
  const beside = section.charts.some((chart) => chart.companion)
  const skeleton = section.charts.length === 0   // a row declared without charts (dtm new): say how to add one
  if (!charts.length && !extra && !skeleton) return null
  return (
    <section className={`playback-section${beside ? '' : ' playback-draw'} ${open ? '' : 'collapsed'}`} data-section={section.title}
      style={open ? { flexGrow: section.height > 0 ? section.height : 1 } : undefined}>
      <div className="playback-analysis-row">
        <SectionTitle open={open} onToggle={() => setOpen((value) => !value)}>{section.title}</SectionTitle>
        {extra}
      </div>
      {open && (
        <>
          {meta?.length > 0 && <div className="playback-meta">{meta.map((label) => <span key={label}>{label}</span>)}</div>}
          {skeleton && <ChartsWanted file="twin/charts/app_panel.py" />}
          <div className="playback-row" ref={beside ? null : ref}>
            {section.charts.map((chart) => {
              const panel = shown[chart.title]
              const line = panel ? (
                <div className="playback-line" key={chart.title} ref={beside && chart.companion ? ref : null}>
                  <LineChart title={panel.title} unit={panel.unit} unitRight={panel.series.some((item) => item.axis === 'right') ? panel.unitRight : ''}
                    series={panel.series} height={height} {...chartProps} />
                </div>
              ) : null
              return chart.companion && companions[chart.companion]
                ? <Fragment key={chart.title}>{companions[chart.companion]}{line}</Fragment>
                : line
            })}
          </div>
        </>
      )}
    </section>
  )
}

function PracticeBoard({ session, stats, title, onRename, stored, saving, onSave }) {
  const [corrOpen, setCorrOpen] = useState(true)
  const charts = useChartSpec()
  const [chartCode, setChartCode] = useState(false)
  const [chartCodeOpened, setChartCodeOpened] = useState(false) // stays mounted so unsaved edits survive closing it
  const [chartFocus, setChartFocus] = useState(null) // chart the code cursor is in
  const [rangeSlot, setRangeSlot] = useState(null)   // Start/End fields, at the right of the view selector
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
  // View selector: same bar as the Digital Twin pane (Physical Device · Twin · Compare · Failure Reaction)
  const viewBar = (
    <>
      <span className="view-tabs" role="tablist" aria-label="App view">
        {views.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={v === item.id}
            className={v === item.id ? 'on' : ''}
            onClick={() => setView(item.id)}
          >
            {item.label}
          </button>
        ))}
      </span>
      <span className="view-tabbar-range" ref={setRangeSlot} />
    </>
  )
  const headRef = useRef(head)
  const endRef = useRef(cut.t1)
  const rateRef = useRef(1)
  const playingRef = useRef(false)
  // Charts declared in twin/charts (build_playback_dashboard), drawn with the columns of the session
  const panels = useMemo(() => buildPanels(charts.specs.playback, session.columns, { needData: true, t: session.t }), [charts.specs, session])
  const shown = useMemo(() => Object.fromEntries(panels.map((panel) => [panel.title, { ...panel, series: inView(panel.series, v) }])
    .filter(([, panel]) => panel.series.length)), [panels, v])
  const heatSession = useMemo(() => (
    v === 'twin' && tw?.temperature
      ? { ...session, filtered: tw.temperature, raw: tw.temperature, duty: tw.heaterDuty || session.duty }
      : session
  ), [session, v, tw])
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
  const sectionMeta = {
    'Temperature Analysis': [formatDuration(stats.t1 - stats.t0), `${stats.cMin.toFixed(1)}–${stats.cMax.toFixed(1)} °C`],
    'Actuator Analysis': drawMeta,
    'Extrusion Analysis': feedMeta,
  }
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
    <div className="twin-pane-row playback-board-row">
    <div className="playback-board">
      <SessionTitle
        value={title}
        onRename={onRename}
        stored={stored}
        saving={saving}
        onSave={onSave}
        middle={viewBar}
        actions={<CodeButton open={chartCode} onClick={() => { setChartCodeOpened(true); setChartCode((open) => !open) }} />}
      />
      <div className="twin-pane-main">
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
        <div className="playback-scroll" data-board={v === 'reaction' ? 'reaction' : 'playback'}>
        <ChartFocus board={v === 'reaction' ? 'reaction' : 'playback'} focus={chartCode ? chartFocus : null} />
        {v === 'reaction' ? (
          <FailureReaction
            session={session}
            spec={charts.specs.reaction}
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
              </div>
            )}
          />
        ) : (
        <>
        {charts.error && <p className="refresh-error">{charts.error}</p>}
        {charts.specs.playback.sections.map((section, i) => (
          <BoardSection
            key={section.title}
            section={section}
            shown={shown}
            meta={sectionMeta[section.title]}
            extra={null}
            companions={{ heatmap: (
              <TemperatureHeatmap session={heatSession} range={cut} mark={head} reveal={follow} onSeek={seek} onRangeChange={zoomRange} dim={diameterDim} />
            ) }}
            chartProps={{ t: session.t, xRange: trimmed ? [cut.t0, cut.t1] : null, cursorIndex: cursor, reveal: follow, onSeek: seek, onRangeChange: zoomRange, dim: diameterDim }}
          />
        ))}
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
          fieldsSlot={rangeSlot}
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
              <RunTwinBadge info={session.twinRun} up />
            </div>
          )}
        />
      </footer>
      </div>
    </div>
      {/* Charts code: right of everything, full height from the top of the board */}
      {chartCodeOpened && (
        <CodeDrawer open={chartCode} storageKey="chart-code-width-app">
          <CodeEditor file="charts_app" columns={Object.keys(session.columns || {})} onFocusChart={setChartFocus} onSaved={() => charts.reload()} onClose={() => setChartCode(false)} />
        </CodeDrawer>
      )}
    </div>
  )
}

export default function PlayBack() {
  const [pane, setPane] = useState('app')
  const [twinBarSlot, setTwinBarSlot] = useState(null)
  const [twinCodeSlot, setTwinCodeSlot] = useState(null)
  const [twinRangeSlot, setTwinRangeSlot] = useState(null)
  const [mapOpened, setMapOpened] = useState(false)
  const [twinView, setTwinView] = useState('figure')
  // Physical Device, Webcam and Compare need data from the FrED: shown only while the twin is connected to it
  const [fredOn, setFredOn] = useState(false)
  const FRED_ONLY = ['real', 'webcam', 'compare']
  // Tester view: the Digital Twin pane as a viewer of a shared session sees it, on this computer (no Failure, no controls,
  // no other panes), to hand the screen to someone after queueing the failures
  const [tester, setTester] = useState(false)
  const [game, setGame] = useState(null)
  const twinTabs = TWIN_TABS.filter((item) => (fredOn || !FRED_ONLY.includes(item.id)) && !(tester && item.id === 'failure'))
  const shownTwinView = twinTabs.some((item) => item.id === twinView) ? twinView : 'twin'
  if (pane === 'modelation' && !mapOpened) setMapOpened(true)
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

  // Quick actions on the home screen: open the twin (or its Failure view), or the MCP sign-in
  const quickAction = (id) => {
    if (id === 'mcp') {
      window.dispatchEvent(new Event('orion:signin'))
      return
    }
    setPane('twin')
    setTwinView(id === 'failure' ? 'failure' : 'twin')
  }

  return (
    <div className="playback">
      {!tester && (
      <header className="playback-bar">
        <div className="playback-lead">
          <OrionSignIn />
        </div>
        <div className="playback-views" role="tablist" aria-label="Playback views">
          {PANES.map((item) => (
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
      )}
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
          cloud ? <ExperimentLibrary onOpen={openCloud} onAction={quickAction} /> : (
            <div className="playback-empty">
              {/* No project yet (no cloud data): welcome without the @name */}
              <h1 className="playback-welcome">Welcome to Digital Twin Modeler</h1>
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
          <GameFrame game={game} player="Tester" off={!tester}>
          {/* One bar: title · view selector · Start/End · actions */}
          <div className="view-tabbar shaded unified">
            <span className="twin-map-heading">
              <h1 className="twin-map-title">Digital Twin <span>&amp; Physical Device</span></h1>
            </span>
            <span className="view-tabs" role="tablist" aria-label="Digital twin view">
              {twinTabs.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={shownTwinView === item.id}
                  className={shownTwinView === item.id ? 'on' : ''}
                  onClick={() => setTwinView(item.id)}
                >
                  {item.label}
                </button>
              ))}
            </span>
            <span className="view-tabbar-range" ref={setTwinRangeSlot} />
            <span className="view-tabbar-actions" ref={setTwinBarSlot} />
            {!tester && <ShareButton />}
            <button type="button" className={`code-toggle tester-toggle${tester ? ' on' : ''}`} aria-pressed={tester} title={tester ? 'Back to your own view, with the controls and the failures' : 'Show this pane as a viewer sees it: no controls and no failure names, on this computer'} onClick={() => setTester((value) => !value)}>
              {tester ? 'Exit tester' : 'Tester'}
            </button>
          </div>
          <div className="twin-pane-row">
          <div className="twin-pane-main">
          <PlaybackTwin tester={tester} view={shownTwinView} onView={setTwinView} onFredOn={setFredOn} onGame={setGame} barSlot={twinBarSlot} codeSlot={twinCodeSlot} rangeSlot={twinRangeSlot} />
          </div>
          {/* Charts code drawer lands here: right of the whole twin layout, under the bar */}
          <div className="twin-code-slot" ref={setTwinCodeSlot} />
          </div>
          </GameFrame>
        </div>
        {pane === 'ai' && <AiView />}
        {pane === 'settings' && <SettingsView />}
        {mapOpened && (
          <div className="playback-twin-keep" hidden={pane !== 'modelation'}>
            <TwinMap />
          </div>
        )}
      </main>
    </div>
  )
}
