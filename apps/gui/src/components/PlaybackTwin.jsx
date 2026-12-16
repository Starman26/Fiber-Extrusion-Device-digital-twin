import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import DiameterGauge from './DiameterGauge.jsx'
import RangeCutter from './RangeCutter.jsx'
import TemperatureHeatmap, { sessionStats } from './TemperatureHeatmap.jsx'
import TwinCharts, { chartSpecs, CodeButton, fixCharts, useChartSpec, useTwinCharts } from './TwinCharts.jsx'
import CodeEditor, { CodeDrawer } from './CodeEditor.jsx'
import ChartFocus from './ChartFocus.jsx'
import ProcessFigure from './ProcessFigure.jsx'
import WebcamView, { cameraStore } from './WebcamView.jsx'
import { isShadowed } from '../chartSpec.js'
import { actuateFred, cancelFault, deleteRunFile, fredFault, fredPhase, liveCommand, liveEvents, runFileText, startFaultNow, startFred, startLive } from '../liveTwin.js'
import { cloud, findExperiment, uploadExperiment } from '../experiments.js'
import { uploadRunClips } from '../clipUpload.js'
import { faultLabel, useFaults } from '../faults.js'
import { fetchTwinVersion } from '../twinVersion.js'
import { LIVE_ROWS, liveStore } from '../liveStore.js'
import { gameBoard, gameProgress, shareEnd, shareTap, useShare } from '../share.js'
import FailureQuiz, { AnswerList } from './FailureQuiz.jsx'
import { scrubData } from '../viewOnly.js'
import { TwinVersionBadge } from './TwinVersion.jsx'

const MODES = [['closed', 'Close loop'], ['open', 'Open loop'], ['off', 'Off']]

// Cold start: all setpoints 0, loops off
const DEFAULTS = {
  machine: 'mit', t_end: 600, seed: 1, first_dt: 0,
  temperature_setpoint: 0, temperature_kp: 1.5, temperature_ki: 0.01, temperature_kd: 0.05, heater_mode: 'off', heater_pwm: 0,
  rpm_setpoint: 0, motor_kp: 0.5, motor_ki: 0.5, motor_kd: 0.05, motor_mode: 'off', motor_pwm: 0,
  feed_rpm: 0, fan_pwm: 0, diameter_setpoint: 0,
}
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
const APPLY_DELAY_MS = 500 // debounce before sending edits
const FRED_KEY = 'fredTarget'
const VIA_KEY = 'fredVia' // 'ip': straight to the Pi (or a session CSV) · 'mcp': through ORION (control as ORION actions)
const DEVICE_KEY = 'fredDevice'
const stored = (key, fallback = '') => { try { return localStorage.getItem(key) || fallback } catch { return fallback } }
const SETUP_KEY = 'playback-twin-setup'

// "host", "host:port" or a session CSV path to replay
function fredRequest(target) {
  const text = String(target || '').trim().replace(/^"|"$/g, '')
  if (/\.csv$/i.test(text)) return { replay: text, speed: 1 }
  const [host, port] = text.split(':')
  return { host, port: Number(port) || 5555 }
}

const fmt = (v, d = 3) => (Number.isFinite(v) ? v.toFixed(d) : '—')
const MODE_LABEL = { closed: 'Close loop', open: 'Open loop', off: 'Off' }

function shortTarget(target) {
  const text = String(target || '').trim().replace(/^"|"$/g, '')
  return text.split(/[/\\]/).filter(Boolean).pop() || text
}

function spanOf(values, digits, unit) {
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
  return `${lo.toFixed(digits)}–${hi.toFixed(digits)}${unit ? ` ${unit}` : ''}`
}

function modeOf(closed, open, raw) {
  if (raw === 'closed' || raw === 'open' || raw === 'off') return raw
  if (closed) return 'closed'
  if (open) return 'open'
  return 'off'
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
  if (!data?.series) return null
  for (const name of names) {
    const values = data.series[name]
    if (values?.some(Number.isFinite)) return values
  }
  return null
}

function twinHeatSession(data, source = 'real') {
  if (!data?.t?.length) return null
  const filtered = source === 'twin'
    ? seriesOf(data, ['temperature_filtered_C_twin', 'temperature_filtered_C_sync'])
    : seriesOf(data, ['temperature_filtered_C', 'measured_temperature'])
  const raw = source === 'twin'
    ? null
    : seriesOf(data, ['hot_end_temperature_C', 'temperature_raw_C', 'temperature_raw'])
  const setpoint = seriesOf(data, ['target_temperature_C', 'temperature_setpoint'])
  const duty = source === 'twin'
    ? seriesOf(data, ['heater_duty_pct_twin'])
    : seriesOf(data, ['heater_duty_pct', 'heater_duty'])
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
  let target = -Infinity
  for (const value of session.setpoint) if (Number.isFinite(value) && value > target) target = value
  const max = Math.min(100, Math.max(stats.cMax, target))
  const min = Math.min(stats.cMin, max - 8)
  return { min, max }
}

const CAMERA = '#1f5fbf'
const IG = '#0e8a9c'
const TWIN_FREE = '#d08a00'
const TWIN_SYNC = '#7b3fa0'

function seriesValues(series, ...names) {
  for (const name of names) {
    const values = series?.[name]
    if (values?.some(Number.isFinite)) return values
  }
  return null
}

function diameterTraces(series) {
  if (!series) return []
  if (!isShadowed(series)) {
    return [
      { name: 'Twin camera', values: seriesValues(series, 'diameter_mm'), color: CAMERA },
      { name: 'Without failure', values: series.fault?.some(Boolean) ? seriesValues(series, 'diameter_mm_healthy') : null, color: TWIN_FREE },
    ].filter((trace) => trace.values)
  }
  return [
    { name: 'Camera', values: seriesValues(series, 'diameter_mm', 'measured_diameter'), color: CAMERA },
    { name: 'IG-028 (extra)', values: seriesValues(series, 'ig_mm_mean_window'), color: IG, min: 0.1 },
    { name: 'Twin', values: seriesValues(series, 'fiber_diameter_mm_twin'), color: TWIN_FREE },
    { name: 'Synced', values: seriesValues(series, 'fiber_diameter_mm_sync'), color: TWIN_SYNC },
  ].filter((trace) => trace.values)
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
    <button type="button" className={`playback-pill loop-btn${on ? ' active' : ''}`} aria-pressed={on} onClick={onClick}>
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

function StatusPill({ on, children }) {
  return <span className={`playback-pill fred-status${on ? ' active' : ''}`}>{children}</span>
}

function Stat({ label, value, range, unit, on = true, hideEmpty = false }) {
  const empty = value == null || value === '—'
  if (hideEmpty && empty && !range) return null
  return (
    <div className={`fred-stat${on ? '' : ' off'}`}>
      <span className="fred-stat-label">{label}{unit ? <span className="field-unit"> {unit}</span> : null}</span>
      <span className="fred-stat-now">{empty ? '—' : value}</span>
      {range ? <span className="fred-stat-range">{range}</span> : <span className="fred-stat-range"> </span>}
    </div>
  )
}

function Kpi({ label, unit, value, hint, pair = false }) {
  return (
    <div className={`fred-kpi${pair ? ' pair' : ''}`}>
      <span className="fred-kpi-label">{label}{unit ? <span className="field-unit"> {unit}</span> : null}</span>
      <strong className="fred-kpi-value">{value}</strong>
      {hint ? <span className="fred-kpi-hint">{hint}</span> : null}
    </div>
  )
}

function pickNow(view, real, twin) {
  if (view === 'twin') return Number.isFinite(twin) ? twin : real
  return real
}

function showNow(view, real, twin, digits) {
  if (view === 'compare') return `${fmt(real, digits)} / ${fmt(twin, digits)}`
  return fmt(pickNow(view, real, twin), digits)
}

// Camera first, IG-028 as fallback
function showDiameter(view, ig, cam, twin) {
  const realText = cam > 0.05 ? fmt(cam) : ig > 0.1 ? `${fmt(ig)} IG` : (Number.isFinite(cam) || Number.isFinite(ig) ? 'no fiber' : '—')
  const twinText = fmt(twin)
  if (view === 'compare') return `${realText} / ${twinText}`
  if (view === 'twin') return Number.isFinite(twin) ? twinText : realText
  return realText
}

function FredControls({ data, idx, target, view = 'real' }) {
  const at = (...names) => {
    if (!data?.series) return NaN
    const i = Math.max(0, idx)
    for (const name of names) {
      const values = data.series[name]
      if (!values?.length) continue
      const v = values[Math.min(i, values.length - 1)]
      if (Number.isFinite(v)) return v
    }
    return NaN
  }
  const flag = (...names) => at(...names) > 0
  const series = (...names) => seriesOf(data, names)
  const rawHeater = data?.series?.heater_mode?.[Math.min(idx, (data.series.heater_mode?.length || 1) - 1)]
  const rawMotor = data?.series?.motor_mode?.[Math.min(idx, (data.series.motor_mode?.length || 1) - 1)]
  const heater = modeOf(flag('device_started'), flag('heater_open_loop_enabled'), rawHeater)
  const motor = modeOf(flag('dc_motor_close_loop_enabled'), flag('dc_motor_open_loop_enabled'), rawMotor)
  const tSet = at('target_temperature_C', 'temperature_setpoint', 'temperature_setpoint_logged_C')
  const tReal = at('temperature_filtered_C', 'measured_temperature', 'hot_end_temperature_C')
  const tTwin = at('temperature_filtered_C_twin', 'temperature_filtered_C_sync')
  const tDuty = at('heater_duty_pct', 'heater_duty')
  const tPwm = at('heater_open_loop_pwm_pct', 'heater_pwm')
  const tKp = at('temperature_kp')
  const tKi = at('temperature_ki')
  const tKd = at('temperature_kd')
  const mSet = at('motor_setpoint_rpm', 'rpm_setpoint', 'spooler_setpoint_rpm')
  const mReal = at('spooler_rpm', 'measured_rpm')
  const mTwin = at('spooler_rpm_twin', 'spooler_rpm_sync')
  const mDuty = at('spooler_duty_pct', 'motor_duty')
  const mPwm = at('dc_motor_open_loop_pwm_pct', 'motor_pwm')
  const mKp = at('motor_kp')
  const mKi = at('motor_ki')
  const mKd = at('motor_kd')
  const feed = at('extrusion_motor_rpm', 'feed_rpm', 'extruder_rpm_logged')
  const fan = at('fan_duty_pct', 'fan_pwm', 'fan_duty', 'fan_duty_logged_pct')
  const dSet = at('target_diameter_mm', 'diameter_setpoint', 'diameter_setpoint_logged_mm')
  const dCam = at('diameter_mm', 'measured_diameter')
  const dIg = at('ig_mm_mean_window')
  const dTwin = at('fiber_diameter_mm_sync', 'fiber_diameter_mm_twin')
  const cameraOn = flag('camera_feedback_enabled')
  const waiting = !data?.t?.length
  const pair = view === 'compare'
  const active = [
    heater !== 'off' || tSet > 0 ? `Heater ${MODE_LABEL[heater].toLowerCase()} · ${spanOf(series('target_temperature_C', 'temperature_setpoint', 'temperature_setpoint_logged_C'), 1, '°C') || `${fmt(tSet, 1)} °C`}` : null,
    motor !== 'off' || mSet > 0 ? `Motor ${MODE_LABEL[motor].toLowerCase()} · ${spanOf(series('motor_setpoint_rpm', 'rpm_setpoint', 'spooler_setpoint_rpm'), 1, 'rpm') || `${fmt(mSet, 1)} rpm`}` : null,
    feed > 0 ? `Extrusion · ${spanOf(series('extrusion_motor_rpm', 'feed_rpm', 'extruder_rpm_logged'), 2, 'rpm') || `${fmt(feed, 2)} rpm`}` : null,
    fan > 0 ? `Fan · ${spanOf(series('fan_duty_pct', 'fan_pwm', 'fan_duty', 'fan_duty_logged_pct'), 0, '%') || `${fmt(fan, 0)} %`}` : null,
    dSet > 0 ? `Diameter target · ${spanOf(series('target_diameter_mm', 'diameter_setpoint', 'diameter_setpoint_logged_mm'), 3, 'mm') || `${fmt(dSet)} mm`}` : null,
    cameraOn ? 'Camera feedback on' : null,
  ].filter(Boolean)
  return (
    <>
      <p className="gui-label fred-follow" title={String(target || '')}>
        {waiting ? `Waiting for rows from ${shortTarget(target)}…` : `Following ${shortTarget(target)} · ${data.t.length} rows`}
      </p>
      <div className="fred-kpis">
        <Kpi label="Temperature" unit="°C" value={showNow(view, tReal, tTwin, 1)} hint={pair ? 'device / twin' : null} pair={pair} />
        <Kpi label="Diameter" unit="mm" value={showDiameter(view, dIg, dCam, dTwin)} hint={pair ? 'device / twin' : null} pair={pair} />
        <Kpi label="Spooler" unit="rpm" value={showNow(view, mReal, mTwin, 1)} hint={pair ? 'device / twin' : null} pair={pair} />
        <Kpi label="Extrusion" unit="rpm" value={fmt(feed, 2)} />
        <Kpi label="Fan" unit="%" value={fmt(fan, 0)} />
      </div>
      <div className="fred-meta">
        {active.length ? active.map((text) => <span key={text}>{text}</span>) : <span>No setpoints active yet</span>}
      </div>
      <Block title="Temperature" action={<StatusPill on={heater !== 'off'}>{MODE_LABEL[heater]}</StatusPill>}>
        <div className="fred-stats">
          <Stat label="Setpoint" unit="°C" value={fmt(tSet, 1)} range={spanOf(series('target_temperature_C', 'temperature_setpoint', 'temperature_setpoint_logged_C'), 1, '°C')} on={heater !== 'off' || tSet > 0} />
          <Stat label={pair ? 'Now device / twin' : 'Now'} unit="°C" value={showNow(view, tReal, tTwin, 1)} range={spanOf(series(view === 'twin' ? 'temperature_filtered_C_twin' : 'temperature_filtered_C', 'measured_temperature', 'hot_end_temperature_C'), 1, '°C')} />
          <Stat label="Heater duty" unit="%" value={fmt(tDuty, 0)} range={spanOf(series('heater_duty_pct', 'heater_duty'), 0, '%')} on={tDuty > 0} />
          {heater === 'open' && <Stat label="Open loop PWM" unit="%" value={fmt(tPwm, 0)} range={spanOf(series('heater_open_loop_pwm_pct'), 0, '%')} />}
        </div>
        {[tKp, tKi, tKd].some(Number.isFinite) && (
          <p className="fred-pid">Kp {fmt(tKp, 2)} · Ki {fmt(tKi, 3)} · Kd {fmt(tKd, 2)}</p>
        )}
      </Block>
      <Block title="DC spooling motor" action={<StatusPill on={motor !== 'off'}>{MODE_LABEL[motor]}</StatusPill>}>
        <div className="fred-stats">
          <Stat label="Setpoint" unit="rpm" value={fmt(mSet, 1)} range={spanOf(series('motor_setpoint_rpm', 'rpm_setpoint', 'spooler_setpoint_rpm'), 1, 'rpm')} on={motor !== 'off' || mSet > 0} />
          <Stat label={pair ? 'Now device / twin' : 'Now'} unit="rpm" value={showNow(view, mReal, mTwin, 1)} range={spanOf(series(view === 'twin' ? 'spooler_rpm_twin' : 'spooler_rpm', 'measured_rpm'), 1, 'rpm')} />
          <Stat label="Duty" unit="%" value={fmt(mDuty, 0)} range={spanOf(series('spooler_duty_pct', 'motor_duty'), 0, '%')} on={mDuty > 0} />
          {motor === 'open' && <Stat label="Open loop PWM" unit="%" value={fmt(mPwm, 0)} range={spanOf(series('dc_motor_open_loop_pwm_pct'), 0, '%')} />}
        </div>
        {[mKp, mKi, mKd].some(Number.isFinite) && (
          <p className="fred-pid">Kp {fmt(mKp, 2)} · Ki {fmt(mKi, 2)} · Kd {fmt(mKd, 2)}</p>
        )}
      </Block>
      <Block title="Extrusion and fan" action={<StatusPill on={feed > 0 || fan > 0}>{feed > 0 || fan > 0 ? 'On' : 'Off'}</StatusPill>}>
        <div className="fred-stats">
          <Stat label="Extrusion" unit="rpm" value={fmt(feed, 2)} range={spanOf(series('extrusion_motor_rpm', 'feed_rpm', 'extruder_rpm_logged'), 2, 'rpm')} on={feed > 0} />
          <Stat label="Fan PWM" unit="%" value={fmt(fan, 0)} range={spanOf(series('fan_duty_pct', 'fan_pwm', 'fan_duty', 'fan_duty_logged_pct'), 0, '%')} on={fan > 0} />
        </div>
      </Block>
      <Block title="Diameter" action={<StatusPill on={cameraOn || dSet > 0}>{cameraOn ? 'Camera feedback' : dSet > 0 ? 'Target on' : 'Off'}</StatusPill>}>
        <div className="fred-stats">
          <Stat label="Target" unit="mm" value={fmt(dSet)} range={spanOf(series('target_diameter_mm', 'diameter_setpoint', 'diameter_setpoint_logged_mm'), 3, 'mm')} on={dSet > 0} />
          <Stat label={pair ? 'Now device / twin' : 'Now'} unit="mm" value={showDiameter(view, dIg, dCam, dTwin)} />
          {view !== 'twin' && <Stat label="Camera" unit="mm" value={fmt(dCam)} range={spanOf(series('diameter_mm', 'measured_diameter'), 3, 'mm')} />}
          {view !== 'twin' && Number.isFinite(dIg) && <Stat label="IG-028 (extra)" unit={dIg > 0.1 ? 'mm' : ''} value={dIg > 0.1 ? fmt(dIg) : 'no fiber'} range={spanOf(series('ig_mm_mean_window'), 3, 'mm')} on={dIg > 0.1} />}
        </div>
      </Block>
    </>
  )
}

// Limits match the FrED GUI widgets
const ACTUATE = [
  { key: 'target_temperature_C', label: 'Temperature', unit: '°C', min: 65, max: 150, step: 1, knob: true },
  { key: 'extrusion_motor_rpm', label: 'Extrusion', unit: 'rpm', min: 0, max: 2, step: 0.01, knob: true },
  { key: 'fan_duty_pct', label: 'Fan duty', unit: '%', min: 0, max: 100, step: 1, knob: true },
  { key: 'motor_setpoint_rpm', label: 'Spooler setpoint', unit: 'rpm', min: 0, max: 60 },
  { key: 'target_diameter_mm', label: 'Target diameter', unit: 'mm', min: 0.3, max: 0.6 },
]

function actuateText(values) {
  return Object.entries(values || {}).map(([key, value]) => {
    const item = ACTUATE.find((a) => a.key === key)
    return item ? `${item.label} ${value} ${item.unit}` : `${key} ${value}`
  }).join(' · ')
}

function machineSetpoints(data) {
  const out = {}
  for (const { key } of ACTUATE) {
    const values = data?.series?.[key]
    let v = NaN
    for (let i = (values?.length || 0) - 1; i >= 0; i -= 1) if (Number.isFinite(values[i])) { v = values[i]; break }
    out[key] = Number.isFinite(v) ? String(Number(v.toFixed(3))) : ''
  }
  return out
}

// Knobs send after APPLY_DELAY_MS, number fields on Enter or blur.
function FredActuate({ data, status, onSend }) {
  const pendingRef = useRef({}) // key -> { value, state: 'typing' | 'edit' | 'sent' | 'acked', at }
  const timer = useRef(null)
  const [, bump] = useState(0)
  const [error, setError] = useState('')
  const machine = machineSetpoints(data)
  const machineRef = useRef(machine)
  machineRef.current = machine
  const pending = pendingRef.current
  const shown = (key) => (pending[key] ? pending[key].value : machine[key])
  const rerender = () => bump((n) => n + 1)

  const flush = () => {
    const values = {}
    const p = pendingRef.current
    let bad = ''
    for (const { key, label, unit, min, max } of ACTUATE) {
      const item = p[key]
      if (!item || item.state !== 'edit') continue
      const v = Number(item.value)
      if (String(item.value).trim() === '' || !Number.isFinite(v) || v < min || v > max) { bad = `${label} must be between ${min} and ${max} ${unit}`; continue }
      if (Math.abs(v - Number(machineRef.current[key])) < 1e-9) { delete p[key]; continue }
      values[key] = v
      p[key] = { ...item, state: 'sent', at: Date.now() }
    }
    setError(bad)
    rerender()
    if (Object.keys(values).length) onSend(values)
  }

  const edit = (key, state = 'edit') => (value) => {
    pendingRef.current[key] = { value, state }
    rerender()
    if (state !== 'edit') return
    clearTimeout(timer.current)
    timer.current = setTimeout(flush, APPLY_DELAY_MS)
  }
  const commit = (key) => {
    const item = pendingRef.current[key]
    if (!item || item.state !== 'typing') return
    item.state = 'edit'
    clearTimeout(timer.current)
    flush()
  }

  // Keep acked values until the rows report them, drop sent edits on refusal.
  useEffect(() => {
    if (!status) return
    const p = pendingRef.current
    if (status.applied) {
      for (const [key, value] of Object.entries(status.applied)) p[key] = { value: String(value), state: 'acked', at: Date.now() }
    } else if (!status.ok) {
      for (const key of Object.keys(p)) if (p[key].state === 'sent') delete p[key]
    }
    rerender()
  }, [status])

  useEffect(() => {
    const p = pendingRef.current
    let changed = false
    for (const [key, item] of Object.entries(p)) {
      const reached = Math.abs(Number(item.value) - Number(machine[key])) < 1e-6
      if (item.state === 'acked' && (reached || Date.now() - item.at > 3000)) { delete p[key]; changed = true }
      if (item.state === 'sent' && Date.now() - item.at > 10000) { delete p[key]; changed = true } // no reply in 10 s
    }
    if (changed) rerender()
  }, [data])

  useEffect(() => () => clearTimeout(timer.current), [])

  const inFlight = Object.values(pending).some((item) => item.state === 'sent' || item.state === 'edit')
  return (
    <section className="gui-block fred-actuate">
      <div className="gui-head diameter-line">
        <span className="gui-toggle">Control the FrED</span>
        <span className="playback-pill fred-status active">{inFlight ? 'Sending…' : 'Live'}</span>
      </div>
      <div className="twin-dials">
        {ACTUATE.filter((item) => item.knob).map(({ key, label, unit, min, max, step }) => (
          <Knob key={key} label={label} unit={unit} min={min} max={max} step={step} value={shown(key) === '' ? min : shown(key)} onChange={edit(key)} />
        ))}
      </div>
      <div className="gui-row">
        {ACTUATE.filter((item) => !item.knob).map(({ key, label, unit, min, max }) => (
          <label key={key} className="gui-field" style={{ width: '7.6rem' }} title={`${min} to ${max} ${unit} · Enter to send`}>
            <span className="gui-label">{label}<span className="field-unit"> {unit}</span></span>
            <input
              className="field-input"
              value={shown(key)}
              onChange={(e) => edit(key, 'typing')(e.target.value)}
              onBlur={() => commit(key)}
              onKeyDown={(e) => { if (e.key === 'Enter') commit(key) }}
            />
          </label>
        ))}
      </div>
      {error && <p className="refresh-error">{error}</p>}
      {status && <p className={status.ok ? 'gui-label' : 'refresh-error'}>{status.text}</p>}
      <p className="gui-label">Changes go to the machine as you make them. The heater and motors are switched on and off at the machine, and the FrED must have “Allow digital twin control” ticked.</p>
    </section>
  )
}

// Twin syncs diameter only in extrusion_ok
const PHASE_TEXT = {
  '': 'Not marked', waiting: 'Waiting', extrusion_ok: 'Extrusion OK',
  fiber_broke: 'Fiber broke', insufficient_material: 'Insufficient material', other: 'Other',
}
const FAULTS = [['fiber_broke', 'Fiber broke'], ['insufficient_material', 'Insufficient material'], ['other', 'Other']]
// shadow_twin.py auto-sets fiber_broke after 3 s with no diameter reading, and back after 3 s with one.

function lastOf(values) {
  for (let i = (values?.length || 0) - 1; i >= 0; i -= 1) if (values[i] !== null && values[i] !== undefined) return values[i]
  return undefined
}

function FiberPhase({ data, canLabel, note, onPhase }) {
  const [other, setOther] = useState(null)
  const t = data?.t || []
  const S = data?.series || {}
  const phase = String(lastOf(S.phase) ?? '')
  const ok = phase === 'extrusion_ok'
  const fault = phase === 'fiber_broke' || phase === 'insufficient_material' || phase === 'other'
  let since = null
  if (S.phase) for (let i = t.length - 1; i >= 0; i -= 1) { if (String(S.phase[i] ?? '') !== phase) break; since = t[i] }

  const pick = (id) => {
    if (id === 'other') { setOther(''); return }
    onPhase(id, 'operator')
  }

  return (
    <section className={`gui-block fiber-phase${fault ? ' alert' : ''}`}>
      <div className="gui-head diameter-line">
        <span className="gui-toggle">Fiber</span>
        <span className={`playback-pill fred-status${ok ? ' active' : ''}`}>{PHASE_TEXT[phase] ?? phase}</span>
      </div>
      {!ok && !fault && (
        <div className="gui-row">
          <button type="button" className="playback-pill active" disabled={!canLabel} onClick={() => onPhase('extrusion_ok', '')}
            title={canLabel ? 'Mark now as the start of good extrusion: the twin starts predicting and syncing the diameter' : 'Only with the real FrED'}>
            Extrusion OK
          </button>
          <span className="gui-label">The twin predicts the diameter from this mark on.</span>
        </div>
      )}
      {ok && <p className="gui-label">Since {fmt(since, 1)} s · a lost fiber is marked by itself after 3 s.</p>}
      {fault && (
        <div className="fiber-alert fiber-banner" role="alert">
          <strong>{PHASE_TEXT[phase]} since {fmt(since, 1)} s. What happened?</strong>
          <div className="gui-row">
            {FAULTS.map(([id, name]) => (
              <button key={id} type="button" className={`playback-pill${id === phase ? ' active' : ''}`} disabled={!canLabel} onClick={() => pick(id)}>{name}</button>
            ))}
            <button type="button" className="playback-pill" disabled={!canLabel} onClick={() => onPhase('extrusion_ok', 'false alarm (operator)')}>False alarm · continue</button>
          </div>
          {other !== null && (
            <div className="gui-row">
              <input className="field-input" autoFocus placeholder="What happened?" value={other} onChange={(e) => setOther(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') { onPhase('other', other); setOther(null) } }} />
              <button type="button" className="playback-pill active" onClick={() => { onPhase('other', other); setOther(null) }}>Mark</button>
              <button type="button" className="playback-pill" onClick={() => setOther(null)}>Cancel</button>
            </div>
          )}
          <span className="gui-label">Back to Extrusion OK by itself when the camera measures again for 3 s.</span>
        </div>
      )}
      {note && <p className={note.ok ? 'gui-label' : 'refresh-error'}>{note.text}</p>}
    </section>
  )
}

const FAULT_STATUS = { queued: 'Queued', active: 'Active', done: 'Done', cancelled: 'Cancelled' }
const mmss = (s) => (Number.isFinite(s) ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}` : '—')

function FailurePanel({ queue, note, twinOnly = false, canPhysical, physicalWhy, now, onSend, onCancel, onNow }) {
  const [kind, setKind] = useState('')
  const [minutes, setMinutes] = useState('')
  const [inTwin, setInTwin] = useState(true)
  const [physical, setPhysical] = useState(true)
  const catalog = useFaults()
  const item = catalog.find((f) => f.id === kind)
  const physicalOk = canPhysical && item?.physical
  const physicalOff = !canPhysical ? physicalWhy : !item ? 'Pick a failure to enable the physical FrED' : !item.physical ? 'This failure exists only in the twin' : ''
  const options = catalog.map((f) => [f.id, `${f.group} · ${f.label}${f.physical || twinOnly ? '' : ' (twin only)'}`])
  const mins = minutes.trim() === '' ? null : Number(minutes.replace(',', '.'))
  const durationBad = mins !== null && !(mins > 0 && mins <= 60)
  const send = () => {
    if (!kind || durationBad) return
    onSend(kind, { twin: inTwin || !physicalOk || !physical, physical: Boolean(physicalOk && physical), duration_s: mins ? Math.round(mins * 60) : null })
  }
  return (
    <section className="gui-block failure-panel">
      <div className="gui-head diameter-line">
        <span className="gui-toggle">Send failure</span>
      </div>
      <div className="gui-row">
        <Pick label="Failure" value={kind} options={options} onChange={setKind} width="100%" placeholder="Select" />
      </div>
      <div className="gui-row">
        <Num label="Duration" unit="min" value={minutes} onChange={setMinutes} width="140px" title="Empty: random 2–4 min. Up to 60 min." />
        {durationBad && <span className="refresh-error">Between 0 and 60 min</span>}
      </div>
      {!twinOnly && (
        <>
          <div className="gui-row failure-targets">
            <label className="twin-inline"><input type="checkbox" checked={inTwin} onChange={(e) => setInTwin(e.target.checked)} /> <span>In the twin</span></label>
            <label className="twin-inline" title={physicalOk ? 'The real machine reproduces it (needs “Allow fault injection” ticked on the FrED)' : physicalOff}>
              <input type="checkbox" checked={Boolean(physicalOk && physical)} disabled={!physicalOk} onChange={(e) => setPhysical(e.target.checked)} /> <span>In the physical FrED</span>
            </label>
          </div>
          {physicalOff && <p className="gui-label">Physical FrED: {physicalOff}</p>}
        </>
      )}
      <div className="gui-row">
        <button type="button" className="playback-pill active" disabled={!kind || durationBad} onClick={send}>Send failure</button>
        <span className="gui-label">Starts 10–20 s after sending, lasts {mins && !durationBad ? `${mins} min` : '2–4 min (random)'}. Labelled by itself.</span>
      </div>
      {note && <p className={note.ok ? 'gui-label' : 'refresh-error'}>{note.text}</p>}
      {queue.length > 0 && (
        <div className="failure-queue">
          {queue.slice().reverse().map((f) => (
            <div key={f.id} className={`failure-item ${f.status}`}>
              <span className={`playback-pill fred-status${f.status === 'active' ? ' active' : ''}`}>{FAULT_STATUS[f.status] || f.status}</span>
              <span className="failure-text">
                <strong>{f.label}</strong>
                <span className="gui-label">
                  {[f.twin && 'twin', f.physical && 'physical FrED'].filter(Boolean).join(' + ')}
                  {f.status === 'queued' && (f.now ? ' · starts now' : ' · starts at a random moment')}
                  {f.status === 'queued' && f.fixed && f.duration_s && ` · lasts ${mmss(f.duration_s)}`}
                  {f.status === 'active' && ` · since ${mmss(f.start_t)} · ${mmss(now - f.start_t)} elapsed`}
                  {f.status === 'done' && ` · ${mmss(f.start_t)} → ${mmss(f.end_t)} (${mmss(f.end_t - f.start_t)})`}
                  {f.note ? ` · ${f.note}` : ''}
                </span>
              </span>
              {f.status === 'queued' && !f.now && (
                <button type="button" className="playback-pill" title="Skip the random wait (goes next if another failure is active)" onClick={() => onNow(f.id)}>Send now</button>
              )}
              {(f.status === 'queued' || f.status === 'active') && (
                <button type="button" className="icon-btn" aria-label={f.status === 'active' ? 'End this failure now' : 'Cancel this failure'} title={f.status === 'active' ? 'End now' : 'Cancel'} onClick={() => onCancel(f.id)}>×</button>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

// Simulator runs only, FrED runs already have a CSV in outputs/
// twin_version / twin_run: which model made the run (twin/versions.json), read back by sessionCsv.js
function snapshotCsv(snap, version) {
  const keys = Object.keys(snap.series || {}).filter((key) => key !== 't_s' && key !== 't')
  const cell = (v) => (v === null || v === undefined || (typeof v === 'number' && !Number.isFinite(v)) ? '' : String(v))
  const tag = [version ? `v${version}` : '', 'alone']
  const lines = [['t_s', ...keys, 'twin_version', 'twin_run'].join(',')]
  for (let i = 0; i < snap.t.length; i += 1) lines.push([cell(snap.t[i]), ...keys.map((key) => cell(snap.series[key][i])), ...tag].join(','))
  return lines.join('\n') + '\n'
}

function localName(date) {
  const two = (n) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())} ${two(date.getHours())}:${two(date.getMinutes())}`
}

// rows and seconds of a run CSV (a run saved later, from outputs/, has no live snapshot to count them)
function csvSpan(text) {
  const lines = text.split(/\r?\n/).filter(Boolean)
  const col = (lines[0] || '').split(',').indexOf('t_s')
  const t = (line) => Number((line || '').split(',')[col])
  const durationS = col >= 0 && lines.length > 2 ? t(lines[lines.length - 1]) - t(lines[1]) : null
  return { rows: Math.max(0, lines.length - 1), durationS: Number.isFinite(durationS) ? durationS : null }
}

// FrED runs left in outputs/ without being saved or discarded (the app closed or reloaded mid-run): save them later
function UnsavedRuns({ onSave, refresh }) {
  const [runs, setRuns] = useState([])
  const [pick, setPick] = useState('')
  useEffect(() => {
    let alive = true
    fetch('/api/live/unsaved').then((r) => (r.headers.get('content-type') || '').includes('json') ? r.json() : null)
      .then((data) => { if (alive && data?.ok) { setRuns(data.runs); setPick(data.runs[0]?.file || '') } }).catch(() => {})
    return () => { alive = false }
  }, [refresh])
  if (!runs.length) return null
  const run = runs.find((r) => r.file === pick) || runs[0]
  return (
    <div className="twin-unsaved" aria-label="Runs not saved yet">
      <select className="field-input" value={run.file} onChange={(e) => setPick(e.target.value)} aria-label={`${runs.length} runs not saved yet`}>
        {runs.map((r) => (
          <option key={r.file} value={r.file}>{r.file.replace(/^shadow_|\.csv$/g, '')} · {(r.bytes / 1e6).toFixed(1)} MB{r.clips ? ` · ${r.clips} clip${r.clips > 1 ? 's' : ''}` : ''}</option>
        ))}
      </select>
      <button type="button" className="playback-pill" title={`${runs.length} FrED run${runs.length > 1 ? 's' : ''} in outputs/ not saved to the database yet`}
        onClick={() => onSave({ kind: 'fred', file: run.file, later: true, clips: run.clips, stamp: new Date(run.modified) })}>Save run…</button>
    </div>
  )
}

function SaveRunDialog({ ask, onClose }) {
  const fred = ask.kind === 'fred'
  const [name, setName] = useState(`${fred ? 'FrED + twin' : 'Twin simulation'} ${localName(ask.stamp)}`)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const minutes = Number.isFinite(ask.durationS) ? (ask.durationS / 60).toFixed(1) : '—'

  const save = async () => {
    if (!cloud) { setError('No database is connected (Settings → Project Settings → Database); the file stays in outputs/.'); return }
    if (!name.trim()) { setError('Give the run a name'); return }
    setError('')
    try {
      setBusy(fred ? 'Reading the run file…' : 'Preparing the CSV…')
      const text = fred ? await runFileText(ask.file) : snapshotCsv(ask.snap, ask.version)
      const { rows, durationS } = Number.isFinite(ask.rows) ? ask : csvSpan(text)
      setBusy('Uploading to the database…')
      const already = await findExperiment(text)
      const experiment = already || await uploadExperiment({
        name, notes: '', filename: fred ? ask.file : `twin_sim_${localName(ask.stamp).replace(/[-: ]/g, '')}.csv`,
        text, durationS, sampleCount: rows,
      })
      // the fault clips (both cameras, rows, fault.json) next to the experiment; their local folders stay
      const clips = fred ? await uploadRunClips(cloud, experiment.id, ask.file, setBusy) : []
      if (fred) {
        setBusy('Deleting the local copy…')
        await deleteRunFile(ask.file)
      }
      const withClips = clips.length ? ` with ${clips.length} fault clip${clips.length > 1 ? 's' : ''}` : ''
      onClose(already ? `This run was already in the database${withClips ? `; added its fault clips (${clips.length})` : ''}; local copy deleted.` : `Saved “${name.trim()}” to the database${withClips}.`)
    } catch (e) {
      setBusy('')
      setError(`${e.message || e}. Nothing was deleted${fred ? `: the file is still in outputs/${ask.file}` : ''}.`)
    }
  }

  const discard = async () => {
    setError('')
    try {
      if (fred) {
        setBusy('Deleting…')
        await deleteRunFile(ask.file)
      }
      onClose('Run discarded.')
    } catch (e) {
      setBusy('')
      setError(e.message || String(e))
    }
  }

  return (
    <div className="twin-save-backdrop" role="presentation">
      <div className="twin-save-dialog" role="dialog" aria-modal="true" aria-labelledby="twin-save-title">
        <h3 id="twin-save-title">{ask.later ? 'Save a run' : 'Run finished'}</h3>
        <p className="gui-label">
          {fred ? 'Real FrED with its twin' : 'Twin simulation'}{Number.isFinite(ask.rows) ? ` · ${ask.rows} rows · ${minutes} min` : ''}{fred ? ` · ${ask.file}` : ''}
        </p>
        {fred && ask.clips > 0 && <p className="gui-label">{ask.clips} fault clip{ask.clips > 1 ? 's' : ''} (both cameras, rows) are saved with it; the local folders stay.</p>}
        <label className="gui-field">
          <span className="gui-label">Name</span>
          <input className="field-input" value={name} onChange={(e) => setName(e.target.value)} disabled={Boolean(busy)} autoFocus />
        </label>
        {error && <p className="refresh-error">{error}</p>}
        {busy && <p className="gui-label">{busy}</p>}
        <div className="twin-save-actions">
          <button type="button" className="playback-pill" onClick={discard} disabled={Boolean(busy)}>Discard</button>
          {fred && (error || ask.later) && (
            <button type="button" className="playback-pill" onClick={() => onClose(ask.later && !error ? '' : `Kept in outputs/${ask.file}`)} disabled={Boolean(busy)}>{ask.later && !error ? 'Cancel' : 'Keep local file'}</button>
          )}
          <button type="button" className="playback-pill active" onClick={save} disabled={Boolean(busy)}>Save to database</button>
        </div>
      </div>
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

// label, unit, digits, columns, the twin's column, the columns of its setpoint, smallest reading that is not "no fiber"
const OBSERVED = [
  ['Temperature', '°C', 1, ['temperature_filtered_C', 'measured_temperature'], 'temperature_filtered_C_twin', ['target_temperature_C', 'temperature_setpoint']],
  ['Diameter', 'mm', 3, ['diameter_mm', 'measured_diameter'], 'fiber_diameter_mm_twin', ['target_diameter_mm', 'diameter_setpoint'], 0.05],
  ['IG-028 (extra)', 'mm', 3, ['ig_mm_mean_window'], null, [], 0.1],
  ['Spool', 'rpm', 1, ['spooler_rpm', 'measured_rpm'], 'spooler_rpm_twin', ['motor_setpoint_rpm', 'rpm_setpoint', 'spooler_setpoint_rpm']],
  ['Extrusion', 'rpm', 2, ['extrusion_motor_rpm', 'feed_rpm', 'extruder_rpm_logged'], null, []],
  ['Heater duty', '%', 0, ['heater_duty_pct', 'heater_duty'], 'heater_duty_pct_twin', []],
  ['Motor duty', '%', 0, ['spooler_duty_pct', 'motor_duty'], 'spooler_duty_pct_twin', []],
  ['Fan', '%', 0, ['fan_duty_pct', 'fan_duty', 'fan_duty_logged_pct'], null, []],
]

/** Only readings: each variable at the selected row, with its setpoint and what it is compared with. */
// hideFailure: a viewer of a shared session is not told which failure is on
function Observer({ data, idx, hideFailure = false }) {
  if (!data?.t?.length) return <section className="gui-block"><p className="gui-label">{hideFailure ? 'Readings appear when the host runs the twin.' : 'Run the twin, or connect to the FrED, to see readings.'}</p></section>
  const i = Math.min(idx, data.t.length - 1)
  const at = (names) => {
    for (const name of names) {
      const v = data.series[name]?.[i]
      if (Number.isFinite(v)) return v
    }
    return NaN
  }
  const shadowed = isShadowed(data.series)
  const failed = !shadowed && data.series.fault?.some(Boolean)
  const fault = data.series.fault?.[i]
  return (
    <dl className="observer">
      {OBSERVED.filter(([, , , names]) => names.some((name) => data.series[name])).map(([label, unit, digits, names, twin, setpoints, floor]) => {
        const text = (v) => (!Number.isFinite(v) ? '—' : floor && v <= floor ? 'no fiber' : v.toFixed(digits))
        const value = at(names)
        const target = at(setpoints)
        const notes = [
          target > 0 && `target ${target.toFixed(digits)}`,
          shadowed && twin && `twin ${text(at([twin]))}`,
          failed && data.series[`${names[0]}_healthy`] && `without failure ${text(at([`${names[0]}_healthy`]))}`,
        ].filter(Boolean)
        return (
          <div key={label}>
            <dt>{label}</dt>
            <dd>
              <strong>{text(value)}</strong>{floor && !(value > floor) ? null : <span> {unit}</span>}
              {notes.length > 0 && <small>{notes.join(' · ')}</small>}
            </dd>
          </div>
        )
      })}
      {!hideFailure && (
      <div>
        <dt>Failure</dt>
        <dd><strong className="observer-text">{fault ? faultLabel(fault) : 'none'}</strong></dd>
      </div>
      )}
      <div>
        <dt>Time</dt>
        <dd><strong>{mmss(data.t[i])}</strong></dd>
      </div>
    </dl>
  )
}

const SIDE_VIEWS = [['twin', 'Digital Twin'], ['real', 'Physical'], ['failure', 'Failure'], ['observer', 'Observer']]

const TWIN_READOUT_KEY = 'twin-readout'

function TwinReadout({ data, idx, fred = false }) {
  const [shown, setShown] = useState(() => {
    try { return localStorage.getItem(TWIN_READOUT_KEY) !== 'hidden' } catch { return true }
  })
  const at = (name) => {
    const values = data?.series?.[name]
    if (!values?.length) return NaN
    const v = values[Math.min(idx, values.length - 1)]
    return Number.isFinite(v) ? v : NaN
  }
  const alone = data ? !isShadowed(data.series) : !fred
  const ig = at('ig_mm_mean_window')
  const cam = at('diameter_mm')
  const failed = alone && Boolean(data?.series.fault?.some(Boolean))
  const fault = data?.series?.fault?.[Math.min(idx, data.t.length - 1)]
  const withoutFailure = (name, digits) => (failed ? ` / ${fmt(at(`${name}_healthy`), digits)}` : '')
  const items = alone ? [
    { name: `D Twin camera${failed ? ' / without failure' : ''}`, value: `${fmt(cam)}${withoutFailure('diameter_mm')}`, unit: 'mm' },
    { name: 'D Twin fiber', value: fmt(at('fiber_diameter_mm')), unit: 'mm' },
    { name: `Temperature twin${failed ? ' / without failure' : ''}`, value: `${fmt(at('temperature_filtered_C'), 1)}${withoutFailure('temperature_filtered_C', 1)}`, unit: '°C' },
    { name: `Heater duty${failed ? ' / without failure' : ''}`, value: `${fmt(at('heater_duty_pct'), 1)}${withoutFailure('heater_duty_pct', 1)}`, unit: '%' },
    { name: `Spool twin${failed ? ' / without failure' : ''}`, value: `${fmt(at('spooler_rpm'), 1)}${withoutFailure('spooler_rpm', 1)}`, unit: 'rpm' },
    ...(failed ? [{ name: 'Failure now', value: fault ? faultLabel(fault) : 'none', unit: '' }] : []),
  ] : [
    { name: 'D Camera (real)', value: cam > 0.05 ? fmt(cam) : Number.isFinite(cam) ? 'no fiber' : '—', unit: cam > 0.05 ? 'mm' : '' },
    ...(Number.isFinite(ig) ? [{ name: 'D IG-028 (extra)', value: ig > 0.1 ? fmt(ig) : 'no fiber', unit: ig > 0.1 ? 'mm' : '' }] : []),
    { name: 'D Twin, inputs only', value: fmt(at('fiber_diameter_mm_twin')), unit: 'mm' },
    { name: 'D Twin, synced to camera', value: fmt(at('fiber_diameter_mm_sync')), unit: 'mm' },
    { name: 'D Residual camera - twin', value: fmt(at('residual_mm')), unit: 'mm' },
    { name: 'Level learned k_sync', value: fmt(at('k_sync')), unit: '' },
    { name: 'Temperature device / twin', value: `${fmt(at('temperature_filtered_C'), 1)} / ${fmt(at('temperature_filtered_C_twin'), 1)}`, unit: '°C' },
    { name: 'Spool device / twin', value: `${fmt(at('spooler_rpm'), 1)} / ${fmt(at('spooler_rpm_twin'), 1)}`, unit: 'rpm' },
  ]
  const toggle = () => {
    setShown(!shown)
    try { localStorage.setItem(TWIN_READOUT_KEY, shown ? 'hidden' : 'shown') } catch { /* private mode */ }
  }
  const label = shown ? 'Hide variables' : 'Show variables'
  // Same eye toggle as the App view's variable shelf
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
          {items.map((item) => (
            <span key={item.name} className="playback-var">
              <span className="playback-var-name">{item.name}</span>
              <strong>{item.value}</strong>
              {item.unit ? <span className="playback-var-unit">{item.unit}</span> : null}
            </span>
          ))}
        </div>
      ) : <span className="playback-shelf-hint">Variables hidden</span>}
    </div>
  )
}

export default function PlaybackTwin({ view: chartView = 'twin', onView: setChartView = () => {}, barSlot = null, codeSlot = null, rangeSlot = null, onFredOn = () => {}, onRunning = () => {}, onGame = null, watch = null, tester = false }) {
  // watch: the feed of a shared session (share.js). The run comes from the host and nothing here can change it.
  // tester: this computer's own run shown as a viewer would see it (no controls, nothing that names the failure),
  // to hand the screen to someone; the run goes on underneath and comes back as it is when the mode is left.
  const viewOnly = Boolean(watch) || tester
  const [form, setForm] = useState(DEFAULTS)
  const [changes, setChanges] = useState([])
  const [draft, setDraft] = useState({ t: '', key: '', value: '', label: '' })
  const [rawData, setData] = useState(null)
  const data = useMemo(() => (tester ? scrubData(rawData) : rawData), [rawData, tester])
  const [running, setRunning] = useState(false)
  const [paused, setPaused] = useState(false)
  const [error, setError] = useState('')
  const [cut, setCut] = useState({ t0: 0, t1: 600, head: 0 })
  const [fredTarget, setFredTarget] = useState(() => stored(FRED_KEY))
  const [via, setVia] = useState(() => stored(VIA_KEY, 'ip'))
  const [fredDevice, setFredDevice] = useState(() => stored(DEVICE_KEY))
  const [devices, setDevices] = useState({ loading: false, list: null, error: '' })
  const [linkVia, setLinkVia] = useState('ip') // how the connected FrED was reached
  const overMcp = linkVia === 'mcp'
  const replaying = !overMcp && Boolean(fredRequest(fredTarget).replay)
  const loadDevices = async () => {
    setDevices({ loading: true, list: null, error: '' })
    try {
      const body = await (await fetch('/api/orion/devices')).json()
      if (!body.ok) throw new Error(/orion login|session/i.test(body.error || '') ? 'Not signed in to ORION: use Sign in for MCP at the top left.' : body.error)
      setDevices({ loading: false, list: body.devices, error: '' })
      if (!fredDevice && body.devices.length) setFredDevice((body.devices.find((d) => d.connected) || body.devices[0]).id)
    } catch (e) {
      setDevices({ loading: false, list: null, error: e.message || String(e) })
    }
  }
  const pickVia = (next) => {
    setVia(next)
    try { localStorage.setItem(VIA_KEY, next) } catch { /* storage unavailable */ }
    if (next === 'mcp' && !devices.list && !devices.loading) loadDevices()
  }
  useEffect(() => { if (!watch && via === 'mcp') loadDevices() }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const [fredOn, setFredOn] = useState(false)
  const cam = useRef(null)
  if (!cam.current) cam.current = cameraStore()
  const [fredMode, setFredMode] = useState('watch') // 'watch' | 'control'
  // The tab bar shows Physical Device and Compare only while the FrED is connected
  useEffect(() => { onFredOn(fredOn) }, [fredOn]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { onRunning(running) }, [running]) // eslint-disable-line react-hooks/exhaustive-deps
  const [actStatus, setActStatus] = useState(null)
  const [saveAsk, setSaveAsk] = useState(null)
  const [saveNote, setSaveNote] = useState('')
  const [phaseNote, setPhaseNote] = useState(null)
  const lastAsk = useRef('set') // request a {refused} refers to
  const phaseWait = useRef(null)
  const [faultQueue, setFaultQueue] = useState([])
  const [faultNote, setFaultNote] = useState(null)
  const [dockOpen, setDockOpen] = useState(true)
  // The timeline dock and the sidebar's foot (IP / MCP) beside it share one height, the taller
  // of the two contents, so their top lines always meet. Each one's own content height is
  // measured from its children, which the shared min-height never changes (so no loop).
  const dockRef = useRef(null)
  // The foot is only there while the sidebar is open: a callback ref re-runs the effect when it comes back
  const [foot, setFoot] = useState(null)
  const [dockHeight, setDockHeight] = useState(0)
  useEffect(() => {
    const dock = dockRef.current
    if (!dock || !foot || typeof ResizeObserver === 'undefined') { setDockHeight(0); return undefined }
    const natural = (el) => {
      const style = getComputedStyle(el)
      const kids = [...el.children].filter((kid) => getComputedStyle(kid).position !== 'absolute')
      const column = style.display.includes('flex') && style.flexDirection.startsWith('column')
      const gap = column ? (parseFloat(style.rowGap) || 0) * Math.max(0, kids.length - 1) : 0
      const inner = kids.reduce((sum, kid) => {
        const k = getComputedStyle(kid)
        return sum + kid.offsetHeight + (parseFloat(k.marginTop) || 0) + (parseFloat(k.marginBottom) || 0)
      }, 0)
      return Math.ceil(inner + gap + parseFloat(style.paddingTop) + parseFloat(style.paddingBottom)
        + parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth))
    }
    const measure = () => setDockHeight(Math.max(natural(dock), natural(foot)))
    const sizes = new ResizeObserver(measure)
    const watch = () => {
      sizes.disconnect()
      for (const el of [dock, foot, ...dock.children, ...foot.children]) sizes.observe(el)
      measure()
    }
    // Rows come and go (saved runs, notes, a folded dock): watch the new children too
    const rows = new MutationObserver(watch)
    rows.observe(dock, { childList: true })
    rows.observe(foot, { childList: true })
    watch()
    return () => { sizes.disconnect(); rows.disconnect() }
  }, [foot])
  const [setupOpen, setSetupOpen] = useState(() => { try { return localStorage.getItem(SETUP_KEY) !== 'collapsed' } catch { return true } })
  const toggleSetup = () => {
    const next = !setupOpen
    setSetupOpen(next)
    try { localStorage.setItem(SETUP_KEY, next ? 'open' : 'collapsed') } catch { /* private mode */ }
  }
  // An error is only readable in the extended view
  useEffect(() => { if (error) setSetupOpen(true) }, [error])
  const charts = useChartSpec(form.machine)
  const [chartCode, setChartCode] = useState(false)
  const [chartCodeOpened, setChartCodeOpened] = useState(false) // stays mounted so unsaved edits survive closing it
  const [chartFocus, setChartFocus] = useState(null) // chart the code cursor is in
  const r = useTwinCharts(data, charts.spec)
  // The sidebar has its own view; choosing a chart tab brings the matching one
  const [side, setSide] = useState('twin')
  const sides = SIDE_VIEWS.filter(([id]) => id !== 'real' || fredOn)
  const shownSide = sides.some(([id]) => id === side) ? side : 'twin'
  const sideTitle = SIDE_VIEWS.find(([id]) => id === shownSide)[1]
  useEffect(() => { if (SIDE_VIEWS.some(([id]) => id === chartView)) setSide(chartView) }, [chartView])
  useEffect(() => { noteAction(`side:${shownSide}`) }, [shownSide]) // eslint-disable-line react-hooks/exhaustive-deps
  const num = (value) => (String(value).trim() === '' ? null : Number(value))
  const liveRef = useRef(null)
  // Which failure is it? Asked to whoever only watches (viewer or Tester view) while a failure is active: the answer,
  // the time from the alarm and what was opened meanwhile. A viewer's goes to the host (graded there); the tester's stays here.
  const share = useShare()
  const [watchAlarm, setWatchAlarm] = useState(null)
  const [myAnswers, setMyAnswers] = useState({})
  const [testerAnswers, setTesterAnswers] = useState([])
  const quiz = useRef(null)
  const activeFault = faultQueue.find((f) => f.status === 'active') || null
  const alarm = watch ? watchAlarm : tester && activeFault ? { id: activeFault.id } : null
  const alarmKey = alarm ? `${rawData?.id ?? ''}:${alarm.id}` : ''
  // When the failure started, on the clock of the data: the charts that changed since then are tinted red.
  // A viewer of a shared session is not told when, so it counts from the moment its alarm came.
  const [watchSince, setWatchSince] = useState(null)
  useEffect(() => { setWatchSince(watchAlarm ? rawData?.t?.[rawData.t.length - 1] ?? null : null) }, [watchAlarm?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  const faultSince = Number.isFinite(activeFault?.start_t) ? activeFault.start_t : (watch && watchAlarm ? watchSince : null)
  const noteAction = (action) => {
    const q = quiz.current
    if (q && !q.done) q.actions.push({ t_ms: Date.now() - q.t0, action })
  }
  useEffect(() => {
    if (!viewOnly || !alarm) { quiz.current = null; return }
    quiz.current = { id: alarm.id, t0: Date.now(), actions: [], done: false }
    setSide('failure')
  }, [viewOnly, alarm?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { noteAction(`view:${chartView}`) }, [chartView]) // eslint-disable-line react-hooks/exhaustive-deps
  const answerFault = (kind) => {
    const q = quiz.current
    if (!q || q.done || !alarm) return
    q.done = true
    const record = { fault_id: alarm.id, answer: kind, response_ms: Date.now() - q.t0, actions: q.actions, answered_at: new Date().toISOString() }
    setMyAnswers((current) => ({ ...current, [alarmKey]: { answer: kind, ms: record.response_ms } }))
    if (watch) watch.answer(record)
    else {
      setTesterAnswers((list) => [...list, { ...record, who: 'Tester', run: rawData?.id ?? '', truth: activeFault?.kind ?? null, correct: kind === activeFault?.kind }])
      endFault(alarm.id) // answered: the failure ends and the process goes back to normal (a shared session keeps it on for the other viewers)
    }
  }
  // The quiz around the pane (GameFrame): failures over out of all, and the ranking. A viewer gets it from the host;
  // the Tester view counts its own queue and answers.
  const [watchGame, setWatchGame] = useState(null)
  // Seconds left to answer: the failure ends at end_t on the run's clock (the host's, for a viewer)
  const endT = watch ? watchAlarm?.end_t : activeFault?.end_t
  const runT = rawData?.t?.length ? rawData.t[rawData.t.length - 1] : null
  const left = alarm && Number.isFinite(endT) && Number.isFinite(runT) ? Math.max(0, Math.ceil(endT - runT)) : null
  const game = useMemo(() => {
    if (watch) {
      const board = (watchGame?.board || []).map((b) => ({ ...b, me: b.id === watch.me }))
      return { progress: watchGame?.progress || { done: 0, total: 0 }, current: alarm ? watchGame?.current || null : null, board, alarm: Boolean(alarm), answered: Boolean(myAnswers[alarmKey]), left }
    }
    if (!tester) return null
    const answers = testerAnswers.map((a) => ({ ...a, participant: 'tester' }))
    const answered = Boolean(myAnswers[alarmKey])
    const board = gameBoard(answers, [['tester', 'Tester']], (a) => a.fault_id === activeFault?.id && a.run === (rawData?.id ?? '')).map((b) => ({ ...b, me: true, now: Boolean(alarm) && answered }))
    return { progress: gameProgress(faultQueue), current: alarm ? { answered: answered ? 1 : 0, players: 1 } : null, board, alarm: Boolean(alarm), answered, left }
  }, [left, watch, watchGame, tester, testerAnswers, faultQueue, activeFault?.id, rawData?.id, alarm?.id, myAnswers, alarmKey]) // eslint-disable-line react-hooks/exhaustive-deps
  // Host of a shared session: once every viewer here has answered the failure on now, it ends
  useEffect(() => {
    const all = share.allAnswered
    if (viewOnly || !all || !activeFault || all.id !== activeFault.id) return
    endFault(activeFault.id)
    setFaultNote({ ok: true, text: `Everyone answered: ${faultLabel(activeFault.kind)} ended.` })
  }, [share.allAnswered]) // eslint-disable-line react-hooks/exhaustive-deps
  const gameKey = JSON.stringify(game)
  useEffect(() => { onGame?.(game) }, [gameKey]) // eslint-disable-line react-hooks/exhaustive-deps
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
    if (!run || run.watch) return
    run.source?.close()
    clearInterval(run.timer)
    shareEnd()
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
  }, [r.idx])

  const cursor = indexAt(gaugeSession.t, data ? (data.t[Math.min(r.idx, data.t.length - 1)] ?? cut.head) : cut.head)
  const heat = useMemo(() => twinHeatSession(data, 'real'), [data])
  const heatColor = useMemo(() => (heat ? heatScale(heat) : null), [heat])
  const twinHeat = useMemo(() => twinHeatSession(data, 'twin'), [data])
  const twinHeatColor = useMemo(() => (twinHeat ? heatScale(twinHeat) : null), [twinHeat])
  const lastT = data?.t?.length ? data.t[data.t.length - 1] : 0
  const following = running && Math.abs(cut.head - lastT) < 0.05
  const statusIdx = data?.t?.length ? (fredOn ? data.t.length - 1 : indexAt(data.t, cut.head)) : 0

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

  const flush = (tail) => {
    const run = liveRef.current
    if (!run || !run.store.t.length) return
    // a long run redraws less often (1 s at 8000 rows), and not at all without new rows
    const now = performance.now()
    if (!tail && (run.store.total === run.drawn || now - run.drawnAt < run.store.t.length / 8)) return
    run.drawn = run.store.total
    run.drawnAt = now
    const prevN = nRef.current
    const next = run.store.toData(tail)
    const n = next.t.length
    const follow = prevN === 0 || idxRef.current >= prevN - 2
    const prevMax = prevN && run.shown ? run.shown[run.shown.length - 1] : 0
    const looking = run.shown?.[idxRef.current]
    run.shown = next.t
    nRef.current = n
    setData(next)
    const head = next.t[n - 1]
    setCut((current) => {
      const t1 = current.t1 >= prevMax - 1e-6 ? Math.max(0.2, head) : current.t1
      return { t0: current.t0, t1, head: follow ? Math.min(head, t1) : current.head }
    })
    if (follow) r.setIdx(n - 1)
    else if (n < prevN && looking !== undefined) r.setIdx(indexAt(next.t, looking))
  }

  const finish = (end) => {
    const run = liveRef.current
    if (!run) return
    run.source?.close()
    clearInterval(run.timer)
    for (const timeout of Object.values(run.pending)) clearTimeout(timeout)
    liveRef.current = null
    shareEnd()
    if (run.store.t.length) {
      liveRef.current = run
      flush({ live: false, fail_t: end?.fail_t ?? null, setpoints: end?.setpoints ?? {}, schedule: end?.schedule ?? [] })
      liveRef.current = null
    }
    setRunning(false)
    setPaused(false)
  }

  // Viewer of a shared session: the same store and redraw as a run of this computer, fed by the host
  useEffect(() => {
    if (!watch) return undefined
    const live = { id: 'watch', watch: true, store: null, source: watch, timer: null, pending: {} }
    liveRef.current = live
    watch.onmessage = (msg) => {
      if (msg.head) {
        fixCharts(msg.head.charts)
        cam.current.reset()
        setWatchAlarm(null)
        nRef.current = 0
        setData(null)
        setCut({ t0: 0, t1: 600, head: 0 })
        live.store = liveStore({ ...msg.head, id: `live-${msg.head.run}` }, LIVE_ROWS)
        live.drawn = 0
        live.shown = null
        setFredOn(Boolean(msg.head.fred))
        setSide(msg.head.fred ? 'real' : 'twin')
        setRunning(true)
        return
      }
      if (msg.row) { live.store?.push(msg); cam.current.take(msg); return }
      if (msg.game) { setWatchGame(msg.game); return }
      if (msg.alarm !== undefined) { setWatchAlarm(msg.alarm); return }
      if (cam.current.take(msg)) return
      if (msg.end) { if (live.store?.t.length) flush({ live: false }); setWatchAlarm(null); setRunning(false) }
    }
    live.timer = setInterval(() => { if (live.store) flush() }, FLUSH_MS)
    return () => { clearInterval(live.timer); watch.onmessage = null; if (liveRef.current === live) liveRef.current = null }
  }, [watch]) // eslint-disable-line react-hooks/exhaustive-deps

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

  const askSave = (live) => {
    if (!live || live.asked) return
    live.asked = true
    const snap = live.store?.t.length ? live.store.toData() : null
    if (!snap) {
      if (live.file) deleteRunFile(live.file).catch(() => {}) // no rows received
      return
    }
    setSaveAsk({ kind: live.file ? 'fred' : 'sim', file: live.file, rows: snap.rows, durationS: snap.duration, snap, stamp: new Date(), version: live.version, clips: cam.current.get().clips.length })
  }

  const clearTwin = () => {
    const run = liveRef.current
    if (run) {
      askSave(run)
      run.cleared = true
      liveRef.current = null
      clearInterval(run.timer)
      for (const timeout of Object.values(run.pending)) clearTimeout(timeout)
      run.source?.close()
      shareEnd()
      liveCommand(run.id, { cmd: 'stop' }).catch(() => {})
    }
    nRef.current = 0
    setData(null)
    setRunning(false)
    setPaused(false)
    setError('')
    setFaultQueue([])
    setFaultNote(null)
    const tEnd = Number(form.t_end) > 0.2 ? Number(form.t_end) : 600
    setCut({ t0: 0, t1: tEnd, head: 0 })
  }

  const openLive = (id) => {
    const live = { id, store: null, source: null, timer: null, pending: {}, started: performance.now() }
    liveRef.current = live
    cam.current.reset()
    nRef.current = 0
    setData(null)
    // model version of this run; also registers a new one if the twin code changed since the last run
    fetchTwinVersion().then((version) => { live.version = version })
    const source = liveEvents(id)
    live.source = source
    source.onmessage = (event) => {
      const msg = JSON.parse(event.data)
      if (live.cleared) return
      shareTap(msg, { fred: Boolean(live.file), charts: chartSpecs() })
      if (msg.ok === false) { setError(msg.error); finish({ stopped: true }); return }
      if (msg.ok === true) { live.store = liveStore({ ...msg, id: `live-${id}` }, live.file ? LIVE_ROWS : Infinity); return }
      if (msg.row) { live.store?.push(msg); cam.current.take(msg); if (live.warned) { live.warned = false; setError('') } return }
      if (cam.current.take(msg)) return
      if (msg.actuate_sent) { setActStatus({ ok: true, text: `Sent: ${actuateText(msg.actuate_sent)} · waiting for the FrED…` }); return }
      if (msg.actuated) { setActStatus({ ok: true, applied: msg.actuated, text: `FrED applied: ${actuateText(msg.actuated)}` }); return }
      if (msg.phase_ack) {
        clearTimeout(phaseWait.current)
        const what = `${PHASE_TEXT[msg.phase_ack] ?? msg.phase_ack}${msg.note ? ` (${msg.note})` : ''}`
        setPhaseNote({ ok: true, text: msg.local ? `Marked in the twin: ${what}. The Pi does not record phases yet (old twin_link.py / data_retrieval.py there).` : `Marked on the FrED: ${what}` })
        return
      }
      if (msg.faults) { setFaultQueue(msg.faults); return }
      if (msg.fault_ack !== undefined) {
        if (msg.fault_ack) setFaultNote({ ok: true, text: `The FrED is playing: ${faultLabel(msg.fault_ack)}` })
        return
      }
      if (msg.refused) {
        if (lastAsk.current === 'phase') { clearTimeout(phaseWait.current); setPhaseNote({ ok: false, text: `FrED refused: ${msg.refused}` }) }
        else if (lastAsk.current === 'fault') setFaultNote({ ok: false, text: `FrED refused: ${msg.refused}` })
        else setActStatus({ ok: false, text: `FrED refused: ${msg.refused}` })
        return
      }
      if (msg.warning) { live.warned = true; setError(msg.warning); return }
      if (msg.end) { finish(msg); askSave(live); return }
      if (msg.exit !== undefined && liveRef.current === live) { if (msg.exit) setError(msg.stderr || `twin exited with code ${msg.exit}`); finish({ stopped: true }); askSave(live) }
    }
    source.onerror = () => { if (liveRef.current === live) { setError('lost the connection to the live twin'); finish({ stopped: true }); askSave(live) } }
    live.timer = setInterval(() => { if (live.store) flush() }, FLUSH_MS)
    return live
  }

  const connectFred = async () => {
    if (liveRef.current) clearTwin()
    const request = via === 'mcp' ? { saiph: fredDevice.trim() } : fredRequest(fredTarget)
    if (via === 'mcp' && !request.saiph) { setError('Pick the FrED of your ORION account to follow'); return }
    if (via !== 'mcp' && !request.host && !request.replay) { setError('Type the IP of the FrED (Raspberry Pi) or the path of a session CSV'); return }
    try { localStorage.setItem(via === 'mcp' ? DEVICE_KEY : FRED_KEY, via === 'mcp' ? request.saiph : fredTarget.trim()) } catch { /* storage unavailable */ }
    setLinkVia(via)
    setError('')
    setRunning(true)
    setFredOn(true)
    setFredMode('watch')
    setSide((current) => (current === 'twin' ? 'real' : current))
    setActStatus(null)
    setPhaseNote(null)
    setFaultQueue([])
    setFaultNote(null)
    setSaveNote('')
    try {
      const { id, file } = await startFred(request)
      openLive(id).file = file
    } catch (e) {
      setError(e.message)
      setRunning(false)
      setFredOn(false)
    }
  }

  const disconnectFred = () => {
    const run = liveRef.current
    if (run) liveCommand(run.id, { cmd: 'stop' }).catch(() => {})
    finish({ stopped: true })
    askSave(run)
    setFredOn(false)
    setFredMode('watch')
  }

  const sendActuate = (values) => {
    const run = liveRef.current
    if (!run) { setActStatus({ ok: false, text: 'Not connected to the FrED' }); return }
    lastAsk.current = 'set'
    setActStatus({ ok: true, text: `Sending: ${actuateText(values)}…` })
    actuateFred(run.id, values).catch((e) => setActStatus({ ok: false, text: e.message }))
  }

  const sendPhase = (phase, note) => {
    const run = liveRef.current
    if (!run) { setPhaseNote({ ok: false, text: 'Not connected to the FrED' }); return }
    lastAsk.current = 'phase'
    setPhaseNote({ ok: true, text: `Marking ${PHASE_TEXT[phase] ?? phase}…` })
    clearTimeout(phaseWait.current)
    phaseWait.current = setTimeout(() => setPhaseNote({ ok: false, text: 'The FrED did not answer in 5 s. Copy the new twin_link.py, twin_control.py and data_retrieval.py to the Pi and restart run_fred.sh.' }), 5000)
    fredPhase(run.id, phase, note).catch((e) => { clearTimeout(phaseWait.current); setPhaseNote({ ok: false, text: e.message }) })
  }

  const sendFault = (kind, targets) => {
    const run = liveRef.current
    if (!run) { setFaultNote({ ok: false, text: 'Not connected' }); return }
    lastAsk.current = 'fault'
    setFaultNote(null)
    fredFault(run.id, kind, targets).catch((e) => setFaultNote({ ok: false, text: e.message }))
  }

  const nowFault = (faultId) => {
    const run = liveRef.current
    if (run) startFaultNow(run.id, faultId).catch((e) => setFaultNote({ ok: false, text: e.message }))
  }

  const endFault = (faultId) => {
    const run = liveRef.current
    if (run) cancelFault(run.id, faultId).catch((e) => setFaultNote({ ok: false, text: e.message }))
  }

  const run = async () => {
    if (fredOn) { disconnectFred(); return }
    if (running) { pause(); return }
    if (liveRef.current) { resume(); return }
    setRunning(true)
    setError('')
    setFaultQueue([])
    setFaultNote(null)
    setSaveNote('')
    try {
      const initial = {}
      for (const [key] of CHANGEABLE) initial[key] = MODE_KEYS.has(key) ? form[key] : num(form[key])
      const bad = Object.entries(initial).find(([key, value]) => !MODE_KEYS.has(key) && (value === null || Number.isNaN(value)))
      if (bad) throw new Error(`${bad[0].replaceAll('_', ' ')} is not a number`)
      const request = {
        cmd: 'start', model: 'twin', machine: form.machine, seed: num(form.seed) || 1, first_dt: num(form.first_dt) || 0,
        speed: 1, schedule: [{ t: 0, set: { ...initial, label: 'start' } }, ...changes],
      }
      const { id } = await startLive(request)
      openLive(id)
    } catch (e) {
      setError(e.message)
      setRunning(false)
    }
  }

  const chartDrawer = (
    <CodeDrawer open={chartCode} storageKey="chart-code-width-twin">
      <CodeEditor file="charts" onFocusChart={setChartFocus} onSaved={() => charts.reload()} onClose={() => setChartCode(false)} />
    </CodeDrawer>
  )

  return (
    <div className="playback-twin with-gauge">
      {/* Red pulsing aura around the whole window while a failure is active */}
      {(activeFault || (watch && watchAlarm)) && createPortal(<div className="fault-aura" aria-hidden="true" />, document.body)}
      {barSlot && !tester && chartView !== 'figure' && chartView !== 'webcam' && createPortal(
        <CodeButton open={chartCode} onClick={() => { setChartCodeOpened(true); setChartCode((open) => !open) }} />,
        barSlot,
      )}
      <div className="playback-twin-stage">
      <div className="playback-twin-body">
      {chartView === 'figure' ? <ProcessFigure data={data} idx={statusIdx} /> : chartView === 'webcam' ? <WebcamView store={cam.current} connected={fredOn} clips={!viewOnly} /> : (
      <>
      <DiameterGauge
        session={gaugeSession}
        cursor={cursor}
        traces={diameterTraces(data?.series)}
        onSeek={(time) => onCut({ start: cut.t0, end: cut.t1, head: time })}
      />
      <div className="playback-twin-main">
        <ChartFocus board="twin" focus={chartCode ? chartFocus : null} />
        <TwinCharts
          r={r}
          faultSince={faultSince}
          view={chartView}
          onView={setChartView}
          hideSwitch
          notice={charts.error}
          viewRange={[cut.t0, cut.t1]}
          heatPlot={heat && heatColor ? (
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
          ) : null}
          twinHeatPlot={twinHeat && twinHeatColor ? (
            <TemperatureHeatmap
              session={twinHeat}
              range={{ t0: cut.t0, t1: cut.t1 }}
              mark={cut.head}
              reveal={following}
              live
              scale={twinHeatColor}
              onSeek={(time) => onCut({ start: cut.t0, end: cut.t1, head: time })}
              onRangeChange={onHeatRange}
            />
          ) : null}
        />
      </div>
      </>
      )}
      </div>
      {chartView !== 'figure' && <TwinReadout data={data} idx={statusIdx} fred={fredOn} />}
      <footer ref={dockRef} className={`playback-dock playback-twin-dock${dockOpen ? '' : ' collapsed'}`} style={dockHeight ? { minHeight: dockHeight } : undefined}>
        <RangeCutter
          min={tMin}
          max={tMax}
          start={cut.t0}
          end={cut.t1}
          head={cut.head}
          onChange={onCut}
          open={dockOpen}
          onToggle={() => setDockOpen((value) => !value)}
          // No Start/End in the twin: it runs without an end, so there is no period to type in
          hideFields
          // Nothing run yet: no span to show (the twin has no planned length)
          empty={!data?.t?.length}
          actions={viewOnly ? null : (
            <div className="playback-dock-actions">
              <button type="button" className="playback-pill playback-play" onClick={run} aria-pressed={running}>
                {running ? (
                  <svg viewBox="0 0 10 10" aria-hidden="true"><path d="M1.8 1.8h6.4v6.4H1.8z" /></svg>
                ) : (
                  <svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2.1 1.15v7.7L8.7 5z" /></svg>
                )}
                {fredOn ? 'Disconnect' : (running ? 'Stop' : 'Run twin')}
              </button>
              {/* While the twin runs (or follows the FrED live) the range follows the run, so no Whole session */}
              {!running && !fredOn && data?.t?.length > 0 && (
                <button type="button" className="playback-pill" onClick={wholeSession}>Whole session</button>
              )}
              {!running && (data || paused) && (
                <button type="button" className="playback-pill" onClick={clearTwin}>Clear twin</button>
              )}
              <TwinVersionBadge up />
            </div>
          )}
        />
      </footer>
      </div>
      {/* Charts code: in the page's own slot (right of everything, from the selector bar down) when given */}
      {chartCodeOpened && !tester && (codeSlot ? createPortal(chartDrawer, codeSlot) : chartDrawer)}
      <aside className={`playback-twin-setup gui-form${setupOpen ? '' : ' collapsed'}`}>
          {!setupOpen && (
            <button type="button" className="setup-rail" aria-expanded={false} aria-label="Expand setup panel" title="Expand setup panel" onClick={toggleSetup}>
              <svg className="group-chevron prev" viewBox="0 0 16 16" aria-hidden="true">
                <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              <span className="setup-rail-title">{sideTitle}</span>
              {fredOn && <span className="setup-rail-live">Live</span>}
            </button>
          )}
          <div className="side-head">
            <div className="view-tabs side-tabs" role="tablist" aria-label="Sidebar view">
              {sides.map(([id, label]) => (
                <button key={id} type="button" role="tab" aria-selected={shownSide === id} className={shownSide === id ? 'on' : ''} onClick={() => setSide(id)}>
                  {label}
                </button>
              ))}
            </div>
            <button type="button" className="setup-fold" aria-expanded={true} aria-label="Collapse setup panel" title="Collapse setup panel" onClick={toggleSetup}>
              <svg className="group-chevron" viewBox="0 0 16 16" aria-hidden="true">
                <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>
          </div>
          {shownSide === 'failure' && viewOnly && (
            <FailureQuiz alarm={alarm} mine={myAnswers[alarmKey] || null} onAnswer={answerFault} onPick={(kind) => noteAction(`select:${kind}`)} />
          )}
          {shownSide === 'failure' && !viewOnly && (fredOn || running || paused) && (
            <FailurePanel
              queue={faultQueue}
              note={faultNote}
              twinOnly={!fredOn}
              canPhysical={fredOn && fredMode === 'control' && !replaying}
              physicalWhy={replaying ? 'Only with the real FrED, not a replayed CSV' : 'Switch to Control to inject failures in the real FrED'}
              now={data?.t?.length ? data.t[data.t.length - 1] : 0}
              onSend={sendFault}
              onCancel={endFault}
              onNow={nowFault}
            />
          )}
          {shownSide === 'failure' && !viewOnly && <AnswerList answers={[...testerAnswers, ...share.answers]} />}
          {shownSide === 'failure' && !viewOnly && !(fredOn || running || paused) && (
            <section className="gui-block"><p className="gui-label">Run the twin, or connect to the FrED, to send failures.</p></section>
          )}
          {shownSide === 'observer' && <Observer data={data} idx={statusIdx} hideFailure={viewOnly} />}
          {fredOn && shownSide !== 'observer' && <FiberPhase data={data} canLabel={!viewOnly} note={phaseNote} onPhase={sendPhase} />}
          {fredOn && shownSide === 'real' && fredMode === 'control' && !viewOnly && <FredActuate data={data} status={actStatus} onSend={sendActuate} />}
          {fredOn && (shownSide === 'real' || shownSide === 'twin') && (
            <FredControls data={data} idx={statusIdx} target={watch ? 'the host' : fredTarget} view={shownSide === 'twin' ? 'twin' : chartView === 'compare' ? 'compare' : 'real'} />
          )}
          {viewOnly && !fredOn && shownSide === 'twin' && <FredControls data={data} idx={statusIdx} target={watch ? 'the host' : 'the twin'} view="real" />}
          {!viewOnly && !fredOn && shownSide === 'twin' && (
            <div className="side-body">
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
            />
            <Knob label="Fan duty" unit="%" min={0} max={100} value={form.fan_pwm} onChange={set('fan_pwm')} />
          </div>
          {/* Same head as the loop blocks, so Start extrusion lines up with the Start close loop buttons */}
          <section className="gui-block">
            <div className="gui-head extrusion-line">
              <span className="gui-toggle">Extrusion motor</span>
              <button type="button" className={`playback-pill loop-btn${feedOn ? ' active' : ''}`} aria-pressed={feedOn} onClick={toggleFeed}>
                {feedOn ? 'Stop extrusion' : 'Start extrusion'}
              </button>
              <span className="gui-chevron" aria-hidden="true" style={{ visibility: 'hidden', cursor: 'default' }}>
                <svg className="group-chevron" viewBox="0 0 16 16">
                  <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.4" />
                </svg>
              </span>
            </div>
          </section>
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
            </div>
          )}
          {/* Whoever only watches has nothing here (no connect, no saved runs): the foot goes unless there is an error to read */}
          <div className="side-foot" ref={setFoot} style={viewOnly && !error && !saveNote ? { display: 'none' } : dockHeight ? { minHeight: dockHeight } : undefined}>
            {error && <p className="refresh-error">{error}</p>}
            {saveNote && !error && <p className="gui-label twin-save-note">{saveNote}</p>}
            {!viewOnly && !fredOn && !running && <UnsavedRuns onSave={setSaveAsk} refresh={saveNote} />}
            {!viewOnly && !fredOn && (
              <div className="view-tabs side-via" role="tablist" aria-label="How to reach the FrED">
                {[['ip', 'IP', 'Straight to the Raspberry Pi of the FrED on this network (or a session CSV): watch and control'],
                  ['mcp', 'MCP', 'Through your ORION account (Saiph protocol), from anywhere: watch, or control through ORION actions']].map(([id, label, title]) => (
                  <button key={id} type="button" role="tab" aria-selected={via === id} className={via === id ? 'on' : ''} title={title} onClick={() => pickVia(id)}>
                    {label}
                  </button>
                ))}
              </div>
            )}
            {!fredOn && via === 'mcp' && devices.error && <p className="refresh-error">{devices.error}</p>}
            {!viewOnly && (
            <div className="side-connect">
              <button
                type="button"
                className={`playback-pill setup-connect${fredOn ? ' active' : ''}`}
                aria-pressed={fredOn}
                aria-label={fredOn ? 'Disconnect' : 'Connect'}
                title={fredOn ? 'Disconnect' : 'Connect'}
                disabled={!fredOn && running}
                onClick={fredOn ? disconnectFred : connectFred}
              >
                <svg viewBox="0 0 16 16" aria-hidden="true">
                  <path d="M1.8 6.2a9 9 0 0 1 12.4 0M4.2 8.8a5.5 5.5 0 0 1 7.6 0M6.5 11.3a2.2 2.2 0 0 1 3 0M8 13.4v.1" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </button>
              {fredOn ? (
                <>
                  <span className="gui-label side-target" title={overMcp ? fredDevice : fredTarget}>
                    FrED · {overMcp ? `${fredDevice} over MCP` : shortTarget(fredTarget)}
                  </span>
                  <span className="fred-mode" role="group" aria-label="Watch or control the FrED">
                    {[['watch', 'Watch'], ['control', 'Control']].map(([id, name]) => (
                      <button
                        key={id}
                        type="button"
                        className={`playback-pill${fredMode === id ? ' active' : ''}`}
                        aria-pressed={fredMode === id}
                        title={id === 'watch' ? 'Only see the machine and its twin' : 'Also send setpoints to the physical device'}
                        onClick={() => { setFredMode(id); setActStatus(null); if (id === 'control') setSide('real') }}
                      >
                        {name}
                      </button>
                    ))}
                  </span>
                </>
              ) : via === 'mcp' ? (
                <>
                  {devices.list?.length ? (
                    <select className="field-input setup-target" value={fredDevice} aria-label="FrED of your ORION account" onChange={(e) => setFredDevice(e.target.value)}>
                      {devices.list.map((d) => <option key={d.id} value={d.id}>{d.id} · {d.where}{d.connected ? '' : ' (offline)'}</option>)}
                    </select>
                  ) : (
                    <input
                      className="field-input setup-target"
                      value={fredDevice}
                      placeholder={devices.loading ? 'Looking for FrEDs in ORION…' : 'ORION device id, e.g. fred3-lab-1'}
                      aria-label="ORION device id"
                      onChange={(e) => setFredDevice(e.target.value)}
                      onKeyDown={(e) => { if (e.key === 'Enter' && !running) connectFred() }}
                    />
                  )}
                  <button type="button" className="icon-btn" title="Look for FrEDs again" aria-label="Look for FrEDs again" disabled={devices.loading} onClick={loadDevices}>↻</button>
                </>
              ) : (
                <input
                  className="field-input setup-target"
                  value={fredTarget}
                  placeholder="FrED: Pi IP or session CSV"
                  aria-label="Pi IP or session CSV"
                  title="IP of the Raspberry Pi running the FrED 3.0 GUI with the twin (apps/fred3, port 5555), or the path of a session_<stamp>.csv to play it as if live"
                  onChange={(e) => setFredTarget(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter' && !running) connectFred() }}
                />
              )}
            </div>
            )}
          </div>
      </aside>
      {saveAsk && <SaveRunDialog key={saveAsk.stamp.getTime()} ask={saveAsk} onClose={(message) => { setSaveAsk(null); setSaveNote(message || '') }} />}
    </div>
  )
}
