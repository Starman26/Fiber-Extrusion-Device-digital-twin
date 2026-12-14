import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

const MIN_SPAN = 0.2

function formatStamp(seconds) {
  const ms = Math.max(0, Math.round(seconds * 1000))
  const h = Math.floor(ms / 3600000)
  const m = Math.floor((ms % 3600000) / 60000)
  const s = Math.floor((ms % 60000) / 1000)
  const milli = ms % 1000
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}.${String(milli).padStart(3, '0')}`
}

function parseStamp(text) {
  const trimmed = text.trim()
  if (!trimmed) return null
  if (trimmed.includes(':')) {
    const parts = trimmed.split(':').map(Number)
    if (parts.some((n) => !Number.isFinite(n))) return null
    if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if (parts.length === 2) return parts[0] * 60 + parts[1]
    return null
  }
  const n = Number(trimmed)
  return Number.isFinite(n) ? n : null
}

function clampRange(min, max, start, end, head) {
  let t0 = Math.min(Math.max(start, min), max - MIN_SPAN)
  let t1 = Math.max(Math.min(end, max), t0 + MIN_SPAN)
  if (t1 > max) { t1 = max; t0 = Math.min(t0, max - MIN_SPAN) }
  const mark = Math.min(Math.max(head, t0), t1)
  return { start: t0, end: t1, head: mark }
}

function shiftRange(min, max, start, end, head) {
  const dur = Math.max(MIN_SPAN, Math.min(end - start, max - min))
  let t0 = start
  if (t0 < min) t0 = min
  if (t0 + dur > max) t0 = max - dur
  const mark = Math.min(Math.max(head, t0), t0 + dur)
  return { start: t0, end: t0 + dur, head: mark }
}

function placeHead(min, max, start, end, head) {
  const dur = Math.max(MIN_SPAN, Math.min(end - start, max - min))
  const mark = Math.min(Math.max(head, min), max)
  let t0 = start
  if (mark < t0 || mark > t0 + dur) {
    t0 = mark - dur / 2
    if (t0 < min) t0 = min
    if (t0 + dur > max) t0 = max - dur
  }
  return { start: t0, end: t0 + dur, head: mark }
}

function StampField({ label, value, onCommit }) {
  const [text, setText] = useState(formatStamp(value))
  const editing = useRef(false)

  useEffect(() => {
    if (!editing.current) setText(formatStamp(value))
  }, [value])

  const commit = () => {
    editing.current = false
    const next = parseStamp(text)
    if (next == null) setText(formatStamp(value))
    else onCommit(next)
  }

  return (
    <label className="cutter-field">
      <span>{label}</span>
      <input
        value={text}
        spellCheck={false}
        aria-label={label}
        onFocus={() => { editing.current = true }}
        onChange={(e) => setText(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') e.currentTarget.blur()
          if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
          e.preventDefault()
          const step = e.shiftKey ? 1 : 0.1
          onCommit(value + (e.key === 'ArrowUp' ? step : -step))
        }}
      />
    </label>
  )
}

export default function RangeCutter({ min, max, start, end, head, onChange, actions = null, open = true, onToggle = null, fieldsSlot = null, hideFields = false, empty = false }) {
  // Start/End fields: in the cutter, in another element (fieldsSlot), or not at all (hideFields)
  // empty: no data yet, so a bare track with no span, ticks, marker or duration
  const trackRef = useRef(null)
  const drag = useRef(null)
  const span = Math.max(max - min, MIN_SPAN)
  const left = ((start - min) / span) * 100
  const width = ((end - start) / span) * 100
  const headLeft = ((head - min) / span) * 100

  const emit = (nextStart, nextEnd, nextHead) => {
    onChange(clampRange(min, max, nextStart, nextEnd, nextHead))
  }

  const timeAt = (clientX) => {
    const rect = trackRef.current.getBoundingClientRect()
    const u = Math.min(1, Math.max(0, (clientX - rect.left) / (rect.width || 1)))
    return min + u * (max - min)
  }

  const onPointerDown = (e) => {
    const rect = trackRef.current.getBoundingClientRect()
    const x = e.clientX - rect.left
    const xStart = ((start - min) / span) * rect.width
    const xEnd = ((end - min) / span) * rect.width
    const xHead = ((head - min) / span) * rect.width
    let mode = 'seek'
    if (Math.abs(x - xStart) <= 8) mode = 'start'
    else if (Math.abs(x - xEnd) <= 8) mode = 'end'
    else if (Math.abs(x - xHead) <= 7) mode = 'head'
    else if (x > xStart && x < xEnd) mode = 'pending'
    drag.current = { mode, clientX: e.clientX, start, end, head, width: rect.width }
    e.currentTarget.setPointerCapture(e.pointerId)
    if (mode === 'seek' || mode === 'head') onChange(placeHead(min, max, start, end, timeAt(e.clientX)))
  }

  const onPointerMove = (e) => {
    const state = drag.current
    if (!state) return
    const secondsPerPx = (max - min) / (state.width || 1)
    const dt = (e.clientX - state.clientX) * secondsPerPx
    if (state.mode === 'pending') {
      if (Math.abs(e.clientX - state.clientX) < 3) return
      state.mode = 'range'
    }
    if (state.mode === 'start') onChange(clampRange(min, max, state.start + dt, state.end, state.head))
    else if (state.mode === 'end') onChange(clampRange(min, max, state.start, state.end + dt, state.head))
    else if (state.mode === 'range') onChange(shiftRange(min, max, state.start + dt, state.end + dt, state.head + dt))
    else if (state.mode === 'head' || state.mode === 'seek') onChange(placeHead(min, max, state.start, state.end, timeAt(e.clientX)))
  }

  const onPointerUp = (e) => {
    const state = drag.current
    drag.current = null
    if (state?.mode === 'pending') onChange(placeHead(min, max, state.start, state.end, timeAt(e.clientX)))
  }

  const ticks = []
  const rough = span / 6
  const steps = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600]
  const step = steps.find((item) => item >= rough) ?? 3600
  for (let t = Math.ceil(min / step) * step; t <= max - step * 0.25; t += step) ticks.push(t)

  const stampFields = (
    <>
      <StampField label="Start" value={start} onCommit={(value) => emit(value, end, head)} />
      <button type="button" className="cutter-mark" title="Set start to the marker" aria-label="Set start to the marker" onClick={() => emit(head, end, head)}>[</button>
      <StampField label="End" value={end} onCommit={(value) => emit(start, value, head)} />
      <button type="button" className="cutter-mark" title="Set end to the marker" aria-label="Set end to the marker" onClick={() => emit(start, head, head)}>]</button>
    </>
  )

  return (
    <div className={`cutter${open ? '' : ' collapsed'}`}>
      {open && (
        <>
          <div
            className="cutter-track"
            ref={trackRef}
            onPointerDown={empty ? undefined : onPointerDown}
            onPointerMove={empty ? undefined : onPointerMove}
            onPointerUp={empty ? undefined : onPointerUp}
            onPointerCancel={empty ? undefined : onPointerUp}
            onDoubleClick={empty ? undefined : () => onChange({ start: min, end: max, head: Math.min(Math.max(head, min), max) })}
            aria-label="Select the period and the instant"
          >
            {!empty && (
              <>
                <div className="cutter-sel" style={{ left: `${left}%`, width: `${width}%` }} />
                <div className="cutter-handle" style={{ left: `${left}%` }} />
                <div className="cutter-handle" style={{ left: `${left + width}%` }} />
                <div className="cutter-head" style={{ left: `${headLeft}%` }} />
              </>
            )}
          </div>
          <div className="cutter-ticks" aria-hidden="true">
            {!empty && ticks.map((t) => (
              <span key={t} style={{ left: `${((t - min) / span) * 100}%` }}>{formatStamp(t).slice(0, 8)}</span>
            ))}
          </div>
        </>
      )}
      <div className="cutter-fields">
        {onToggle && (
          <button
            type="button"
            className="cutter-fold"
            aria-expanded={open}
            aria-label={open ? 'Collapse playback bar' : 'Expand playback bar'}
            onClick={onToggle}
          >
            <svg className={`group-chevron${open ? ' open' : ''}`} viewBox="0 0 16 16" aria-hidden="true">
              <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        )}
        {open && !hideFields && !fieldsSlot && stampFields}
        {!hideFields && fieldsSlot && createPortal(<span className="cutter-fields-inline">{stampFields}</span>, fieldsSlot)}
        {actions}
        {!empty && (
          <div className="cutter-duration">
            <span>Duration</span>
            <strong>{formatStamp(end - start)}</strong>
          </div>
        )}
      </div>
    </div>
  )
}
