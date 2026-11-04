import { useEffect, useMemo, useRef, useState } from 'react'
import DiameterGauge from './DiameterGauge.jsx'
import RangeCutter from './RangeCutter.jsx'
import TemperatureHeatmap, { sessionStats } from './TemperatureHeatmap.jsx'
import TwinCharts, { useTwinCharts } from './TwinCharts.jsx'
import { liveCommand, liveEvents, startLive } from '../liveTwin.js'

const MODES = [['closed', 'Close loop'], ['open', 'Open loop'], ['off', 'Off']]

// A run starts cold: every setpoint at 0, both loops off, fan and extrusion stopped.
const DEFAULTS = {
  machine: 'mit', t_end: 600, seed: 1, first_dt: 0,
  temperature_setpoint: 0, temperature_kp: 1.5, temperature_ki: 0.01, temperature_kd: 0.05, heater_mode: 'off', heater_pwm: 0,
  rpm_setpoint: 0, motor_kp: 0.5, motor_ki: 0.5, motor_kd: 0.05, motor_mode: 'off', motor_pwm: 0,
  feed_rpm: 0, fan_pwm: 0, diameter_setpoint: 0,
}
const AMBIENT_C = 21.7

const CHANGEABLE = [
  ['temperature_setpoint', 'Temperature setpoint (°C)'], ['temperature_kp', 'Temperature Kp'], ['temperature_ki', 'Temperature Ki'], ['temperature_kd', 'Temperature Kd'],
  ['heater_mode', 'Heater mode (closed/open/off)'], ['heater_pwm', 'Heater open-loop PWM (%)'],
  ['rpm_setpoint', 'Motor setpoint (rpm)'], ['motor_kp', 'Motor Kp'], ['motor_ki', 'Motor Ki'], ['motor_kd', 'Motor Kd'],
  ['motor_mode', 'Motor mode (closed/open/off)'], ['motor_pwm', 'DC motor open-loop PWM (%)'],
  ['feed_rpm', 'Extrusion motor speed (rpm)'], ['fan_pwm', 'Fan duty (%)'], ['diameter_setpoint', 'Target diameter (mm)'],
]
const MODE_KEYS = new Set(['heater_mode', 'motor_mode'])
const RUN_INPUTS = new Set(CHANGEABLE.map(([key]) => key))
const FLUSH_MS = 250
const APPLY_DELAY_MS = 500 // debounce for typed edits sent to a running twin

// Collects the rows streamed by live_twin.py.
function liveStore(head) {
  const store = { id: head.id, machine: head.machine, groups: head.groups, t_end: head.t_end, t: [], series: {}, labels: [], last: null }
  store.push = (msg) => {
    const row = msg.row
    const n = store.t.length
    for (const key of Object.keys(row)) {
      if (!store.series[key]) store.series[key] = new Array(n).fill(null)
      store.series[key].push(row[key])
    }
    for (const key of Object.keys(store.series)) if (store.series[key].length < n + 1) store.series[key].push(null)
    store.t.push(msg.t)
    if (msg.label !== store.last) { store.labels.push({ t: msg.t, label: msg.label }); store.last = msg.label }
  }
  store.toData = (tail = {}) => {
    const series = {}
    for (const [key, values] of Object.entries(store.series)) series[key] = values.slice()
    const t = store.t.slice()
    return {
      ok: true, format: 'twin', model: 'twin', machine: store.machine, id: store.id, live: true, events: [], epoch_start: null,
      groups: store.groups, t, series, labels: store.labels.slice(), rows: t.length, duration: t.length ? t[t.length - 1] - t[0] : 0,
      ...tail,
    }
  }
  return store
}

function indexAt(times, time) {
  if (!times?.length) return 0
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

function seriesOf(data, names) {
  for (const name of names) {
    const values = data.series?.[name]
    if (values?.some(Number.isFinite)) return values
  }
  return null
}

function twinHeatSession(data) {
  if (!data?.t?.length) return null
  const filtered = seriesOf(data, ['temperature_filtered_C', 'measured_temperature'])
  const raw = seriesOf(data, ['hot_end_temperature_C', 'temperature_raw_C', 'temperature_raw'])
  const setpoint = seriesOf(data, ['target_temperature_C', 'temperature_setpoint'])
  const duty = seriesOf(data, ['heater_duty_pct', 'heater_duty'])
  if (!filtered && !raw) return null
  const blank = data.t.map(() => NaN)
  return {
    t: data.t,
    filtered: filtered || raw,
    raw: raw || filtered,
    setpoint: setpoint || blank,
    duty: duty || blank,
  }
}

function heatScale(session) {
  const stats = sessionStats(session)
  const setpoints = session.setpoint.filter(Number.isFinite)
  const target = setpoints.length ? Math.max(...setpoints) : stats.cMax
  const max = Math.min(100, Math.max(stats.cMax, target))
  const min = Math.min(stats.cMin, max - 8)
  return { min, max }
}

const CHART_SLOTS = [
  ['DC Spooling Motor', 'rpm'],
  ['Extrusion and fan', 'rpm'],
  ['Diameter', 'mm'],
]

function ChartSlots() {
  return (
    <div className="screen sim-screen replay-main">
      <div className="replay-body">
        <div className="playback-twin-heat twin-slot-heat">
          <div className="chart-head">
            <span className="chart-title">Temperature<span className="chart-unit"> (°C)</span></span>
          </div>
          <div className="twin-slot-plot" />
        </div>
        <div className="chart-grid">
          {CHART_SLOTS.map(([title, unit]) => (
            <figure key={title} className="chart">
              <figcaption className="chart-head">
                <span className="chart-title">{title}<span className="chart-unit"> ({unit})</span></span>
              </figcaption>
              <div className="twin-slot-plot" />
            </figure>
          ))}
        </div>
      </div>
    </div>
  )
}

function plannedSession(seconds) {
  const end = Number(seconds)
  const tEnd = Number.isFinite(end) && end > 0 ? end : 600
  const step = 1.6
  const n = Math.max(2, Math.ceil(tEnd / step) + 1)
  const t = Array.from({ length: n }, (_, i) => Math.min(tEnd, i * step))
  return { t, diameter: t.map(() => NaN) }
}

function Block({ title, children, action = null }) {
  const [open, setOpen] = useState(true)
  const toggle = () => setOpen((v) => !v)
  return (
    <section className="gui-block">
      <div className="gui-head">
        <button type="button" className="gui-toggle" aria-expanded={open} onClick={toggle}>
          <span>{title}</span>
        </button>
        {action}
        <button type="button" className="gui-chevron" aria-expanded={open} aria-label={open ? `Collapse ${title}` : `Expand ${title}`} onClick={toggle}>
          <svg className={`group-chevron ${open ? 'open' : ''}`} viewBox="0 0 16 16" aria-hidden="true">
            <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>
      {open && children}
    </section>
  )
}

function LoopButton({ on, onClick }) {
  return (
    <button type="button" className={`playback-pill${on ? ' active' : ''}`} aria-pressed={on} onClick={onClick}>
      {on ? 'Stop close loop' : 'Start close loop'}
    </button>
  )
}

function Num({ label, unit, value, onChange, width, title }) {
  return (
    <label className="gui-field" style={width ? { width } : undefined} title={title}>
      <span className="gui-label">{label}{unit ? <span className="field-unit"> {unit}</span> : null}</span>
      <input className="field-input" value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  )
}

const KNOB_START = 135
const KNOB_SWEEP = 270

function knobPoint(deg, radius) {
  const rad = (deg * Math.PI) / 180
  return [44 + radius * Math.cos(rad), 44 + radius * Math.sin(rad)]
}

function knobArc(a0, a1) {
  const [x0, y0] = knobPoint(a0, 30)
  const [x1, y1] = knobPoint(a1, 30)
  const large = a1 - a0 > 180 ? 1 : 0
  return `M ${x0} ${y0} A 30 30 0 ${large} 1 ${x1} ${y1}`
}

function snapKnob(value, step, min, max) {
  const snapped = Math.round((Number(value) || 0) / step) * step
  const digits = step >= 1 ? 0 : Math.min(4, Math.ceil(-Math.log10(step)))
  return Math.min(max, Math.max(min, Number(snapped.toFixed(digits))))
}

function knobText(n, step) {
  if (step >= 1) return String(Math.round(n))
  const digits = Math.min(4, Math.ceil(-Math.log10(step)))
  return n.toFixed(digits).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')
}

function knobValue(deg, min, max, step) {
  const norm = ((deg % 360) + 360) % 360
  let travel = (norm - KNOB_START + 360) % 360
  if (travel > KNOB_SWEEP) travel = travel > KNOB_SWEEP + 45 ? 0 : KNOB_SWEEP
  const raw = min + (travel / KNOB_SWEEP) * (max - min)
  return snapKnob(raw, step, min, max)
}

function Knob({ label, unit, value, onChange, min, max, step = 1, extra = null }) {
  const dial = useRef(null)
  const shown = snapKnob(value, step, min, max)
  const fraction = max === min ? 0 : (shown - min) / (max - min)
  const angle = KNOB_START + fraction * KNOB_SWEEP
  const [x0, y0] = knobPoint(angle, 8)
  const [x1, y1] = knobPoint(angle, 16)
  const [sx0, sy0] = knobPoint(KNOB_START, 32)
  const [sx1, sy1] = knobPoint(KNOB_START, 37)
  const [ex0, ey0] = knobPoint(KNOB_START + KNOB_SWEEP, 32)
  const [ex1, ey1] = knobPoint(KNOB_START + KNOB_SWEEP, 37)
  const name = `${label}${unit ? ` ${unit}` : ''}`

  const commit = (next) => onChange(String(next))
  const fromEvent = (e) => {
    const rect = dial.current.getBoundingClientRect()
    const dx = e.clientX - (rect.left + rect.width / 2)
    const dy = e.clientY - (rect.top + rect.height / 2)
    if (dx * dx + dy * dy < 36) return
    commit(knobValue(Math.atan2(dy, dx) * 180 / Math.PI, min, max, step))
  }

  return (
    <div className="gui-field knob-field">
      <span className="gui-label">{name}</span>
      <div
        className="knob-dial"
        ref={dial}
        role="slider"
        tabIndex={0}
        aria-label={name}
        aria-valuemin={min}
        aria-valuemax={max}
        aria-valuenow={shown}
        aria-valuetext={`${knobText(shown, step)} ${unit || ''}`.trim()}
        onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); e.currentTarget.focus(); fromEvent(e) }}
        onPointerMove={(e) => { if (e.currentTarget.hasPointerCapture(e.pointerId)) fromEvent(e) }}
        onKeyDown={(e) => {
          const keyStep = e.shiftKey ? step * 10 : step
          const next = {
            ArrowUp: shown + keyStep, ArrowRight: shown + keyStep,
            ArrowDown: shown - keyStep, ArrowLeft: shown - keyStep,
            Home: min, End: max,
          }[e.key]
          if (next === undefined) return
          e.preventDefault()
          commit(snapKnob(next, step, min, max))
        }}
      >
        <svg viewBox="0 0 88 88" aria-hidden="true">
          <path className="knob-track" d={knobArc(KNOB_START, KNOB_START + KNOB_SWEEP)} />
          {fraction > 0 && <path className="knob-value" d={knobArc(KNOB_START, angle)} />}
          <path className="knob-stop" d={`M ${sx0} ${sy0} L ${sx1} ${sy1} M ${ex0} ${ey0} L ${ex1} ${ey1}`} />
          <circle className="knob-face" cx="44" cy="44" r="20" />
          <line className="knob-pointer" x1={x0} y1={y0} x2={x1} y2={y1} />
          <circle className="knob-hub" cx="44" cy="44" r="2.4" />
        </svg>
      </div>
      <span className="knob-scale">
        <span>{knobText(min, step)}</span>
        <strong>{knobText(shown, step)}</strong>
        <span>{knobText(max, step)}</span>
      </span>
      {extra}
    </div>
  )
}

function Pick({ label, value, options, onChange, width, placeholder = '' }) {
  const [open, setOpen] = useState(false)
  const ref = useRef(null)
  const current = options.find(([id]) => id === value)?.[1]

  useEffect(() => {
    if (!open) return undefined
    const close = (e) => { if (!ref.current?.contains(e.target)) setOpen(false) }
    const onKey = (e) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  return (
    <div className={`gui-field pick ${open ? 'open' : ''}`} style={width ? { width } : undefined} ref={ref}>
      <span className="gui-label">{label}</span>
      <button type="button" className={`field-input pick-btn ${open ? 'open' : ''}`} aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className={current ? '' : 'pick-placeholder'}>{current || placeholder}</span>
      </button>
      {open && (
        <div className="pick-pop" role="listbox">
          {options.map(([id, name]) => (
            <button key={id} type="button" role="option" aria-selected={id === value} className={`pick-item ${id === value ? 'active' : ''}`} onClick={() => { onChange(id); setOpen(false) }}>
              {name}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function Pid({ children }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="pid-fold">
      <button type="button" className="pid-toggle" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <svg className={`group-chevron ${open ? 'open' : ''}`} viewBox="0 0 16 16" aria-hidden="true">
          <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        PID settings
      </button>
      {open && <div className="gui-row">{children}</div>}
    </div>
  )
}

export default function PlaybackTwin() {
  const [form, setForm] = useState(DEFAULTS)
  const [changes, setChanges] = useState([])
  const [draft, setDraft] = useState({ t: '', key: '', value: '', label: '' })
  const [data, setData] = useState(null)
  const [running, setRunning] = useState(false)
  const [paused, setPaused] = useState(false)
  const [error, setError] = useState('')
  const [cut, setCut] = useState({ t0: 0, t1: 600, head: 0 })
  const r = useTwinCharts(data)
  const num = (value) => (String(value).trim() === '' ? null : Number(value))
  const liveRef = useRef(null)
  const lastFeed = useRef(0.2)
  const idxRef = useRef(0)
  const nRef = useRef(0)
  idxRef.current = r.idx

  const sendLive = (key, value) => {
    const run = liveRef.current
    if (!run) return
    liveCommand(run.id, { cmd: 'set', set: { [key]: value } }).catch((e) => setError(e.message))
  }
  const set = (key) => (value) => {
    setForm((current) => ({ ...current, [key]: value }))
    const run = liveRef.current
    if (!run || !RUN_INPUTS.has(key)) return
    if (MODE_KEYS.has(key)) { sendLive(key, value); return }
    const parsed = num(value)
    if (parsed === null || Number.isNaN(parsed)) return
    clearTimeout(run.pending[key])
    run.pending[key] = setTimeout(() => sendLive(key, parsed), APPLY_DELAY_MS)
  }
  const onFeed = (value) => {
    const n = Number(value)
    if (n > 0) lastFeed.current = n
    set('feed_rpm')(value)
  }
  const toggleFeed = () => {
    const current = Number(form.feed_rpm)
    if (current > 0) {
      lastFeed.current = current
      set('feed_rpm')(0)
    } else {
      set('feed_rpm')(lastFeed.current)
    }
  }
  const feedOn = Number(form.feed_rpm) > 0

  useEffect(() => () => {
    const run = liveRef.current
    if (!run) return
    run.source?.close()
    clearInterval(run.timer)
    liveCommand(run.id, { cmd: 'stop' }).catch(() => {})
  }, [])

  const gaugeSession = useMemo(() => {
    if (data?.t?.length) {
      const diameter = data.series?.diameter_mm || data.series?.fiber_diameter_mm || data.t.map(() => NaN)
      return { t: data.t, diameter }
    }
    return plannedSession(form.t_end)
  }, [data, form.t_end])

  const tMin = 0
  const tMax = data?.t?.length ? Math.max(0.2, data.t[data.t.length - 1]) : (Number(form.t_end) > 0.2 ? Number(form.t_end) : 600)

  useEffect(() => {
    setCut((current) => {
      const t1 = Math.min(Math.max(current.t1, tMin + 0.2), tMax)
      const t0 = Math.min(Math.max(current.t0, tMin), t1 - 0.2)
      const nextHead = Math.min(Math.max(current.head, t0), t1)
      if (t0 === current.t0 && t1 === current.t1 && nextHead === current.head) return current
      return { t0, t1, head: nextHead }
    })
  }, [tMin, tMax])

  useEffect(() => {
    if (!data?.t?.length) return
    const time = data.t[Math.min(r.idx, data.t.length - 1)]
    setCut((current) => {
      const nextHead = Math.min(Math.max(time, current.t0), current.t1)
      if (Math.abs(current.head - nextHead) < 1e-6) return current
      return { ...current, head: nextHead }
    })
  }, [data, r.idx])

  const cursor = indexAt(gaugeSession.t, data ? (data.t[Math.min(r.idx, data.t.length - 1)] ?? cut.head) : cut.head)
  const heat = useMemo(() => twinHeatSession(data), [data])
  const heatColor = useMemo(() => (heat ? heatScale(heat) : null), [heat])
  const lastT = data?.t?.length ? data.t[data.t.length - 1] : 0
  const following = running && Math.abs(cut.head - lastT) < 0.05
  const fanSample = data ? seriesOf(data, ['fan_duty_pct', 'fan_pwm'])?.[cursor] : null
  const fanDuty = !running && !data ? 0 : (following || !Number.isFinite(fanSample) ? Number(form.fan_pwm) : fanSample)
  const fanLevel = Number.isFinite(fanDuty) ? Math.min(1, Math.max(0, fanDuty / 100)) : 0
  const measuredC = data ? seriesOf(data, ['temperature_filtered_C', 'measured_temperature', 'hot_end_temperature_C', 'temperature_raw_C', 'temperature_raw'])?.[cursor] : null
  const tempLevel = Number.isFinite(measuredC) ? Math.min(1, Math.max(0, (measuredC - AMBIENT_C) / (160 - AMBIENT_C))) : 0

  const onHeatRange = (next) => {
    if (!next) onCut({ start: tMin, end: tMax, head: Math.min(Math.max(cut.head, tMin), tMax) })
    else onCut({ start: next.t0, end: next.t1, head: Math.min(Math.max(cut.head, next.t0), next.t1) })
  }

  const onCut = ({ start, end, head: nextHead }) => {
    setCut({ t0: start, t1: end, head: nextHead })
    if (data) r.jumpTo(nextHead)
  }

  const wholeSession = () => {
    const nextHead = Math.min(Math.max(cut.head, tMin), tMax)
    setCut({ t0: tMin, t1: tMax, head: nextHead })
    if (data) r.jumpTo(nextHead)
  }

  const addChange = () => {
    if (!draft.key) { setError('Choose a variable to change'); return }
    const t = Number(draft.t)
    if (String(draft.t).trim() === '' || !Number.isFinite(t) || t < 0) { setError('Change time must be a number of seconds'); return }
    const raw = String(draft.value).trim()
    if (!raw) { setError('Change value must be a number'); return }
    const value = MODE_KEYS.has(draft.key) ? raw : Number(raw)
    if (!MODE_KEYS.has(draft.key) && Number.isNaN(value)) { setError('Change value must be a number'); return }
    setError('')
    const label = draft.label.trim() || `${draft.key} = ${value}`
    setChanges((current) => [...current, { t, set: { [draft.key]: value, label } }].sort((a, b) => a.t - b.t))
    setDraft({ t: '', key: '', value: '', label: '' })
  }

  // The cursor follows the newest row unless the operator moved it back.
  const flush = (tail) => {
    const run = liveRef.current
    if (!run || !run.store.t.length) return
    const prevN = nRef.current
    const next = run.store.toData(tail)
    const n = next.t.length
    const follow = prevN === 0 || idxRef.current >= prevN - 2
    const prevMax = prevN ? run.store.t[prevN - 1] : 0
    nRef.current = n
    setData(next)
    const head = next.t[n - 1]
    setCut((current) => {
      const t1 = current.t1 >= prevMax - 1e-6 ? Math.max(0.2, head) : current.t1
      return { t0: current.t0, t1, head: follow ? Math.min(head, t1) : current.head }
    })
    if (follow) r.setIdx(n - 1)
  }

  const finish = (end) => {
    const run = liveRef.current
    if (!run) return
    run.source?.close()
    clearInterval(run.timer)
    for (const timeout of Object.values(run.pending)) clearTimeout(timeout)
    liveRef.current = null
    if (run.store.t.length) {
      liveRef.current = run
      flush({ live: false, fail_t: end?.fail_t ?? null, setpoints: end?.setpoints ?? {}, schedule: end?.schedule ?? [] })
      liveRef.current = null
    }
    setRunning(false)
    setPaused(false)
  }

  const pause = () => {
    const run = liveRef.current
    if (!run) return
    clearInterval(run.timer)
    run.timer = null
    liveCommand(run.id, { cmd: 'pause' }).catch((e) => setError(e.message))
    setPaused(true)
    setRunning(false)
  }

  const resume = () => {
    const run = liveRef.current
    if (!run) return
    liveCommand(run.id, { cmd: 'resume' }).catch((e) => setError(e.message))
    if (!run.timer) run.timer = setInterval(() => { if (run.store) flush() }, FLUSH_MS)
    setPaused(false)
    setRunning(true)
  }

  const clearTwin = () => {
    const run = liveRef.current
    if (run) {
      run.cleared = true
      liveRef.current = null
      clearInterval(run.timer)
      for (const timeout of Object.values(run.pending)) clearTimeout(timeout)
      run.source?.close()
      liveCommand(run.id, { cmd: 'stop' }).catch(() => {})
    }
    nRef.current = 0
    setData(null)
    setRunning(false)
    setPaused(false)
    setError('')
    const tEnd = Number(form.t_end) > 0.2 ? Number(form.t_end) : 600
    setCut({ t0: 0, t1: tEnd, head: 0 })
  }

  const run = async () => {
    if (running) { pause(); return }
    if (liveRef.current) { resume(); return }
    setRunning(true)
    setError('')
    try {
      const initial = {}
      for (const [key] of CHANGEABLE) initial[key] = MODE_KEYS.has(key) ? form[key] : num(form[key])
      const bad = Object.entries(initial).find(([key, value]) => !MODE_KEYS.has(key) && (value === null || Number.isNaN(value)))
      if (bad) throw new Error(`${bad[0].replaceAll('_', ' ')} is not a number`)
      const request = {
        cmd: 'start', model: 'twin', machine: form.machine, t_end: num(form.t_end), seed: num(form.seed) || 1, first_dt: num(form.first_dt) || 0,
        speed: 1, schedule: [{ t: 0, set: { ...initial, label: 'start' } }, ...changes],
      }
      const { id } = await startLive(request)
      const live = { id, store: null, source: null, timer: null, pending: {}, started: performance.now() }
      liveRef.current = live
      nRef.current = 0
      setData(null)
      const source = liveEvents(id)
      live.source = source
      source.onmessage = (event) => {
        const msg = JSON.parse(event.data)
        if (live.cleared) return
        if (msg.ok === false) { setError(msg.error); finish({ stopped: true }); return }
        if (msg.ok === true) { live.store = liveStore({ ...msg, id: `live-${id}` }); return }
        if (msg.row) { live.store?.push(msg); return }
        if (msg.warning) { setError(msg.warning); return }
        if (msg.end) { finish(msg); return }
        if (msg.exit !== undefined && liveRef.current === live) { if (msg.exit) setError(msg.stderr || `twin exited with code ${msg.exit}`); finish({ stopped: true }) }
      }
      source.onerror = () => { if (liveRef.current === live) { setError('lost the connection to the live twin'); finish({ stopped: true }) } }
      live.timer = setInterval(() => { if (live.store) flush() }, FLUSH_MS)
    } catch (e) {
      setError(e.message)
      setRunning(false)
    }
  }

  return (
    <div className="playback-twin with-gauge">
      <div className="playback-twin-body">
      <DiameterGauge
        session={gaugeSession}
        cursor={cursor}
        heat={tempLevel}
        onSeek={(time) => onCut({ start: cut.t0, end: cut.t1, head: time })}
      />
      <div className="playback-twin-main">
        <div
          className={`fan-halo${fanLevel > 0 ? ' on' : ''}`}
          style={{ '--fan': fanLevel }}
          aria-hidden="true"
        />
        {data ? (
          <TwinCharts
            r={r}
            viewRange={[cut.t0, cut.t1]}
            skipTitles={heat ? ['Temperature'] : []}
            lead={heat && heatColor ? (
              <div className="playback-twin-heat">
                <TemperatureHeatmap
                  session={heat}
                  range={{ t0: cut.t0, t1: cut.t1 }}
                  mark={cut.head}
                  reveal={following}
                  live
                  scale={heatColor}
                  onSeek={(time) => onCut({ start: cut.t0, end: cut.t1, head: time })}
                  onRangeChange={onHeatRange}
                />
              </div>
            ) : null}
          />
        ) : <ChartSlots />}
      </div>
      <aside className="playback-twin-setup gui-form">
          {error && <p className="refresh-error playback-twin-error">{error}</p>}
          <div className="twin-dials">
            <Knob label="Temperature" unit="°C" min={0} max={160} value={form.temperature_setpoint} onChange={set('temperature_setpoint')} />
            <Knob
              label="Extrusion"
              unit="rpm"
              min={0}
              max={1}
              step={0.01}
              value={form.feed_rpm}
              onChange={onFeed}
              extra={(
                <button type="button" className={`playback-pill${feedOn ? ' active' : ''}`} aria-pressed={feedOn} onClick={toggleFeed}>
                  {feedOn ? 'Stop extrusion' : 'Start extrusion'}
                </button>
              )}
            />
            <Knob label="Fan duty" unit="%" min={0} max={100} value={form.fan_pwm} onChange={set('fan_pwm')} />
          </div>
          <Block
            title="Temperature"
            action={<LoopButton on={form.heater_mode === 'closed'} onClick={() => { const on = form.heater_mode !== 'closed'; set('heater_mode')(on ? 'closed' : 'off') }} />}
          >
            <div className="gui-row">
              <Pick label="Mode" value={form.heater_mode} options={MODES} onChange={set('heater_mode')} width="8.4rem" />
              <Num label="Open loop PWM" unit="%" value={form.heater_pwm} onChange={set('heater_pwm')} width="7.6rem" />
              <Num label="First dt" unit="s" value={form.first_dt} onChange={set('first_dt')} width="5.2rem" />
            </div>
            <Pid>
              <Num label="Kp" value={form.temperature_kp} onChange={set('temperature_kp')} width="4.2rem" />
              <Num label="Ki" value={form.temperature_ki} onChange={set('temperature_ki')} width="4.2rem" />
              <Num label="Kd" value={form.temperature_kd} onChange={set('temperature_kd')} width="4.2rem" />
            </Pid>
          </Block>
          <Block
            title="DC spooling motor"
            action={<LoopButton on={form.motor_mode === 'closed'} onClick={() => { const on = form.motor_mode !== 'closed'; set('motor_mode')(on ? 'closed' : 'off') }} />}
          >
            <div className="gui-row">
              <Num label="Setpoint" unit="rpm" value={form.rpm_setpoint} onChange={set('rpm_setpoint')} width="5rem" />
              <Pick label="Mode" value={form.motor_mode} options={MODES} onChange={set('motor_mode')} width="8.4rem" />
              <Num label="Open loop PWM" unit="%" value={form.motor_pwm} onChange={set('motor_pwm')} width="7.6rem" />
            </div>
            <Pid>
              <Num label="Kp" value={form.motor_kp} onChange={set('motor_kp')} width="4.2rem" />
              <Num label="Ki" value={form.motor_ki} onChange={set('motor_ki')} width="4.2rem" />
              <Num label="Kd" value={form.motor_kd} onChange={set('motor_kd')} width="4.2rem" />
            </Pid>
          </Block>
          <section className="gui-block">
            <div className="gui-head diameter-line">
              <span className="gui-toggle">Diameter</span>
              <label className="twin-inline">
                <span>Target mm</span>
                <input className="field-input" aria-label="Target mm" value={form.diameter_setpoint} onChange={(e) => set('diameter_setpoint')(e.target.value)} />
              </label>
            </div>
          </section>
          <Block title="Changes during the run">
            <div className="gui-row">
              <Num label="at" unit="s" value={draft.t} onChange={(value) => setDraft((current) => ({ ...current, t: value }))} width="4.4rem" />
              <Pick label="set" value={draft.key} options={CHANGEABLE} placeholder="Select" onChange={(key) => setDraft((current) => ({ ...current, key }))} />
              <Num label="to" value={draft.value} onChange={(value) => setDraft((current) => ({ ...current, value }))} width="4.4rem" />
            </div>
            <div className="gui-row">
              <Num label="label (optional)" value={draft.label} onChange={(value) => setDraft((current) => ({ ...current, label: value }))} width="11rem" />
              <button type="button" className="playback-pill" onClick={addChange}>Add</button>
              {changes.length > 0 && <button type="button" className="playback-pill" onClick={() => setChanges([])}>Clear</button>}
            </div>
            {changes.map((change, i) => (
              <div key={`${change.t}-${i}`} className="change-row">
                <span className="mono">{change.t} s</span>
                <span className="change-text">{Object.entries(change.set).filter(([key]) => key !== 'label').map(([key, value]) => `${key} = ${value}`).join(', ')}</span>
                <button type="button" className="icon-btn" aria-label="Remove change" onClick={() => setChanges((current) => current.filter((_, j) => j !== i))}>×</button>
              </div>
            ))}
          </Block>
      </aside>
      </div>
      <footer className="playback-dock playback-twin-dock">
        <RangeCutter
          min={tMin}
          max={tMax}
          start={cut.t0}
          end={cut.t1}
          head={cut.head}
          onChange={onCut}
          actions={(
            <div className="playback-dock-actions">
              <button type="button" className="playback-pill playback-play" onClick={run} aria-pressed={running}>
                {running ? (
                  <svg viewBox="0 0 10 10" aria-hidden="true"><path d="M1.8 1.8h6.4v6.4H1.8z" /></svg>
                ) : (
                  <svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2.1 1.15v7.7L8.7 5z" /></svg>
                )}
                {running ? 'Stop' : 'Run twin'}
              </button>
              <button type="button" className="playback-pill" onClick={wholeSession}>Whole session</button>
              {!running && (data || paused) && (
                <button type="button" className="playback-pill" onClick={clearTwin}>Clear twin</button>
              )}
            </div>
          )}
        />
      </footer>
    </div>
  )
}
